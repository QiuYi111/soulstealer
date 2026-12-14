"""E2E and domain invariant tests for the Tianyi Event-Bus architecture."""

from __future__ import annotations

import asyncio
from pathlib import Path
from fastapi.testclient import TestClient
import pytest

from app.web_server import create_app
from internal.engine.context_manager import ContextAssembler
from internal.engine.history_archive import HistoryArchive
from internal.engine.llm_async import AsyncLLMClient
from internal.engine.mock_llm import SmartMockLLM
from internal.engine.simulator import GameEngine


def test_history_archive_millisecond_lookup():
    archive = HistoryArchive()
    chron = archive.get_month_chronicle("乾隆三十三年五月初一")
    assert len(chron) > 10
    hits = archive.search("德清 割辫 永德", limit=3)
    assert len(hits) >= 1
    assert "content" in hits[0] and "source" in hits[0]


def test_emperor_information_firewall_and_context_isolation(tmp_path: Path):
    engine = GameEngine(saves_dir=tmp_path, llm_client=SmartMockLLM())
    app = create_app(engine=engine)
    client = TestClient(app)

    # 1. Emperor endpoint MUST NOT expose Tianyi Ledger or province ground truth
    r_player = client.get("/api/state")
    assert r_player.status_code == 200
    pdata = r_player.json()
    assert "tianyi_ledger" not in pdata
    assert "tianyi_provinces" not in pdata
    assert "active_policies" not in pdata
    assert "suspects" not in pdata
    assert "emperor_provinces" in pdata
    assert pdata["officials"]["yongde"]["private_secrets"] == []

    # 2. Dev endpoint exposes full Tianyi God-view
    r_dev = client.get("/api/dev/state")
    assert r_dev.status_code == 200
    ddata = r_dev.json()
    assert "tianyi_provinces" in ddata and "weather" in ddata["tianyi_provinces"]["浙江"]
    assert "云南" in ddata["tianyi_provinces"] and "湖广" in ddata["tianyi_provinces"]
    assert len(ddata["tianyi_provinces"]) == 6

    # 3. ContextAssembler isolates TY-001 (only visible to ruan_chenglin & yongde) from zhangbao
    ctx_zhangbao = ContextAssembler.build_official_context(engine.world, "zhangbao", "测试")
    assert "德清知县阮呈麟春间杖责沈士良" not in ctx_zhangbao["debug_layers"]["L2_private"]
    assert "M-001" not in ctx_zhangbao["debug_layers"]["L2_private"]

    # 4. Forwarding M-001 to Zhangbao unlocks it in Zhangbao's L2
    engine.submit_rescript("M-001", "着抄发对质", forward_to_ids=["zhangbao"], spawn_background=False)
    ctx_zhangbao_after = ContextAssembler.build_official_context(engine.world, "zhangbao", "测试")
    assert "M-001" in ctx_zhangbao_after["debug_layers"]["L2_private"]


def test_tianyi_event_bus_and_post_reply_hook(tmp_path: Path):
    engine = GameEngine(saves_dir=tmp_path, llm_client=SmartMockLLM())

    async def _run():
        engine.submit_rescript("M-001", "1 发通报辟谣 2 让邻省查传谣人", spawn_background=True)
        # Wait for background Tianyi + official + post-reply hook tasks
        await asyncio.gather(*list(engine._tasks))

    asyncio.run(_run())

    # Tianyi must have recorded the ground-truth consequences in the unified ledger
    assert any("辟谣" in e.summary for e in engine.world.tianyi_ledger)
    # Yongde responded with a new memorial (both vernacular & classical) AND his <SECRET_ACTION> ran through Tianyi
    assert len(engine.world.memorials) >= 4
    newest = engine.world.memorials[0]
    assert newest.classical_content and newest.classical_content != newest.content
    assert any(e.kind == "official_action" for e in engine.world.tianyi_ledger)


def test_ap_audit_advance_and_save_roundtrip(tmp_path: Path):
    engine = GameEngine(saves_dir=tmp_path, llm_client=SmartMockLLM())
    assert engine.world.ap == 4

    engine.audit_memorial("M-001")
    assert engine.world.ap == 3
    engine.world.ap = 0
    with pytest.raises(ValueError):
        engine.audit_memorial("M-002")

    engine.advance_turn(spawn_background=False)
    assert engine.world.day == 6
    assert engine.world.ap == 3

    saved = engine.save_game("天意测试档")
    assert saved["slot"] == "天意测试档"
    engine.reset()
    assert engine.world.day == 1
    engine.load_game("天意测试档")
    assert engine.world.day == 6


def test_smart_mock_fallback_on_empty_key():
    client = AsyncLLMClient(api_key="", mode="auto")

    async def _run():
        resp = await client.complete("你是【永德】", "【语言风格：白话】请回奏")
        assert "<SECRET_ACTION>" in resp and "<CONTENT>" in resp
        assert client.last_source == "mock_fallback"

    asyncio.run(_run())


def test_fastapi_endpoints_smoke(tmp_path: Path):
    engine = GameEngine(saves_dir=tmp_path, llm_client=SmartMockLLM())
    app = create_app(engine=engine)
    client = TestClient(app)

    assert client.get("/").status_code == 200
    assert client.get("/dev").status_code == 200
    assert client.post("/api/language", json={"style": "classical"}).json()["language_style"] == "classical"
    assert client.post("/api/edict", json={"edict_type": "lenient", "text": ""}).status_code == 200

    r_conclude = client.post("/api/conclude")
    assert r_conclude.status_code == 200
    assert r_conclude.json()["ending"]["id"] == "tianyi_verdict"


def test_context_chronological_newest_memorials_and_ledger(tmp_path: Path):
    from internal.engine.models import Memorial, TianyiEntry

    engine = GameEngine(saves_dir=tmp_path, llm_client=SmartMockLLM())
    # Insert 10 newer private memorials for yongde (index 0 is newest)
    for i in range(1, 11):
        engine.world.memorials.insert(
            0,
            Memorial(
                id=f"M-NEW-{i:02d}",
                day=i + 1,
                date_label=f"乾隆三十三年五月初{i + 1}",
                author_id="yongde",
                author_name="永德",
                author_title="浙江巡抚",
                channel="密折",
                category="危机",
                title=f"新折第{i:02d}号",
                content=f"内容{i:02d}",
            ),
        )
    engine.world.tianyi_ledger.insert(
        0,
        TianyiEntry(
            id="TY-PRIV-ZJ",
            day=3,
            date_label="乾隆三十三年五月初三",
            kind="official_action",
            actor="永德",
            location="浙江",
            summary="浙省保甲连坐密令已传发各县。",
            visible_to=["yongde"],
        ),
    )
    engine.world.tianyi_ledger.insert(
        0,
        TianyiEntry(
            id="TY-PRIV-YN",
            day=3,
            date_label="乾隆三十三年五月初三",
            kind="official_action",
            actor="阿里衮",
            location="云南",
            summary="滇省军需转运密事，不应注入浙江巡抚上下文。",
            visible_to=["aligun"],
        ),
    )

    ctx = ContextAssembler.build_official_context(engine.world, "yongde", "测试后续")
    l2 = ctx["debug_layers"]["L2_private"]
    # Newest 8 memorials (M-NEW-03..M-NEW-10) must be present and in chronological order
    assert "M-NEW-10" in l2
    assert "M-NEW-03" in l2
    assert "M-NEW-01" not in l2
    assert l2.index("M-NEW-03") < l2.index("M-NEW-10")
    # Matching private ledger entry injected, other province's private entry excluded
    assert "浙省保甲连坐密令" in l2
    assert "滇省军需转运密事" not in l2

    # Court context also reads Tianyi Ledger
    court_ctx = ContextAssembler.build_court_context(
        engine.world, "fuheng", ["fuheng", "liutongxun"], [], [], "议江南妖案"
    )
    assert "《天意簿》公开事实" in court_ctx["system_prompt"]


def test_turn_time_stays_until_advance_and_delivers_couriers(tmp_path: Path):
    engine = GameEngine(saves_dir=tmp_path, llm_client=SmartMockLLM())
    initial_count = len(engine.world.memorials)
    engine.world.ap = 2

    # Issuing rescripts keeps world.day on the current turn so player can still hold court
    for m in list(engine.world.memorials):
        engine.submit_rescript(m.id, "着即按律核办。", spawn_background=False)
    assert engine.world.day == 1
    assert engine.get_player_view()["suggest_advance"] is True

    # Advancing turn moves +5 days, replenishes AP, and injects 1 routine memorial
    engine.advance_turn(spawn_background=False)
    assert engine.world.day == 6
    assert engine.world.ap == 5
    assert engine.world.turn_rescripted_count == 0
    assert len(engine.world.memorials) == initial_count + 1


def test_court_requires_in_capital_and_summon_travel_days(tmp_path: Path):
    import pytest

    engine = GameEngine(saves_dir=tmp_path, llm_client=SmartMockLLM())
    assert engine.world.officials["fuheng"].in_capital is True
    assert engine.world.officials["liutongxun"].in_capital is True
    assert engine.world.officials["yongde"].in_capital is False

    # Provincial official cannot be summoned to court immediately
    with pytest.raises(ValueError, match="尚未抵京"):
        engine.start_court(["fuheng", "yongde"], "当面质对")

    # Capital-only officials can start court immediately
    court = engine.start_court(["fuheng", "liutongxun"], "先议军机")
    assert court.active is True
    assert court.participants == ["fuheng", "liutongxun"]

    # Summon yongde (浙江 = 12 days); arrives once day >= 13
    off = engine.summon_to_capital("yongde", spawn_background=False)
    assert off.summon_arrive_day == 13
    engine.advance_turn(spawn_background=False)  # day 6
    assert engine.world.officials["yongde"].in_capital is False
    engine.advance_turn(spawn_background=False)  # day 11
    assert engine.world.officials["yongde"].in_capital is False
    engine.advance_turn(spawn_background=False)  # day 16 >= 13
    assert engine.world.officials["yongde"].in_capital is True
    assert engine.world.officials["yongde"].summon_arrive_day is None

    # Now yongde can join court, and can later return to post
    court2 = engine.start_court(["fuheng", "yongde"], "杭州对质")
    assert "yongde" in court2.participants
    engine.return_to_post("yongde")
    assert engine.world.officials["yongde"].in_capital is False


def test_llm_settings_openai_and_anthropic_persistence_and_payloads(tmp_path: Path):
    cfg_path = tmp_path / "llm_config.json"
    client = AsyncLLMClient(api_key="", mode="auto", config_path=cfg_path)
    engine = GameEngine(saves_dir=tmp_path, llm_client=client)
    app = create_app(engine=engine)
    http = TestClient(app)

    # Save Anthropic config via API
    r_save = http.post(
        "/api/settings/llm",
        json={
            "provider": "anthropic",
            "base_url": "https://api.anthropic.com",
            "api_key": "sk-ant-secret-1234",
            "model": "claude-3-5-sonnet-latest",
        },
    )
    assert r_save.status_code == 200
    body = r_save.json()
    assert body["provider"] == "anthropic"
    assert body["has_api_key"] is True
    assert body["api_key_masked"] == "sk-a...1234"
    assert cfg_path.exists()

    # Check Anthropic endpoint, headers, payload, and response parsing
    assert client._endpoint() == "https://api.anthropic.com/v1/messages"
    headers = client._headers()
    assert headers["x-api-key"] == "sk-ant-secret-1234"
    assert headers["anthropic-version"] == "2023-06-01"
    payload = client._build_payload("sys", "usr", 0.5, None, stream=False)
    assert payload["system"] == "sys"
    assert payload["messages"] == [{"role": "user", "content": "usr"}]
    assert client._parse_complete_response({"content": [{"type": "text", "text": "连通正常"}]}) == "连通正常"

    # Update provider to OpenAI without re-sending api_key -> existing key preserved
    r_get_before = http.get("/api/settings/llm")
    assert r_get_before.status_code == 200
    r_openai = http.post(
        "/api/settings/llm",
        json={
            "provider": "openai",
            "base_url": "https://api.openai.com/v1",
            "api_key": None,
            "model": "gpt-4o-mini",
        },
    )
    assert r_openai.status_code == 200
    assert r_openai.json()["provider"] == "openai"
    assert r_openai.json()["has_api_key"] is True
    assert client._endpoint() == "https://api.openai.com/v1/chat/completions"
    assert client._headers()["Authorization"] == "Bearer sk-ant-secret-1234"


def test_court_at_mention_routing_and_quote(tmp_path: Path):
    import json

    engine = GameEngine(saves_dir=tmp_path, llm_client=SmartMockLLM())
    engine.start_court(["fuheng", "liutongxun"], "江南妖案查办方略")
    court = engine.add_emperor_interjection(
        "@刘统勋 对傅恒所言有何看法？",
        quoted_speaker="傅恒",
        quoted_excerpt="地方官遮遮掩掩",
    )
    last = court.transcript[-1]
    assert last.mentions == ["liutongxun"]
    assert last.quoted_speaker == "傅恒"
    assert last.quoted_excerpt == "地方官遮遮掩掩"

    async def _collect():
        events = []
        async for raw in engine.stream_court_turns(count=2):
            if raw.startswith("data: "):
                events.append(json.loads(raw[6:].strip()))
        return events

    events = asyncio.run(_collect())
    turn_starts = [e["speaker_id"] for e in events if e.get("type") == "turn_start"]
    assert turn_starts[0] == "liutongxun"


def test_court_close_feeds_tianyi_and_courier_delay(tmp_path: Path):
    engine = GameEngine(saves_dir=tmp_path, llm_client=SmartMockLLM())
    engine.start_court(["fuheng", "liutongxun"], "边庭军务与江南妖案举重若轻")
    engine.add_emperor_interjection("@傅恒 @刘统勋 此事举重若轻即可，勿惊扰地方。")

    entry = engine.close_court(spawn_background=False)
    assert entry is not None
    assert engine.world.court.active is False
    assert entry.visible_to == ["fuheng", "liutongxun"]
    assert "yongde" not in entry.visible_to

    # Respect distance: fuheng (in capital) wakes immediately; yongde (浙江) uses historical post-road round-trip
    from internal.engine.models import estimate_roundtrip_days

    expected_delay = estimate_roundtrip_days("浙江", in_capital=False, urgent=True, weather_delay=1)
    assert expected_delay == 18  # 2 * ceil(3100/450)=14 + 3 local + 1 weather
    immediate = engine._enqueue_or_wake(
        ["fuheng", "yongde"],
        trigger_summary="庭寄密谕：江南妖案举重若轻",
        ledger_entry_id=entry.id,
        respect_distance=True,
    )
    assert immediate == []
    assert len(engine.world.pending_dispatches) == 2
    fu_dispatch = next(d for d in engine.world.pending_dispatches if d.target_official_id == "fuheng")
    dispatch = next(d for d in engine.world.pending_dispatches if d.target_official_id == "yongde")
    assert fu_dispatch.deliver_day >= 2
    assert dispatch.deliver_day == 1 + expected_delay

    # Advance to fuheng's deliver_day -> fuheng delivered, yongde still in transit
    engine.world.day = fu_dispatch.deliver_day
    due_fu = engine._process_courier_arrivals(spawn_background=False)
    assert [d.target_official_id for d in due_fu] == ["fuheng"]

    # Advance before yongde's deliver_day -> still in transit
    engine.world.day = dispatch.deliver_day - 1
    assert engine._process_courier_arrivals(spawn_background=False) == []
    assert "yongde" not in entry.visible_to

    # Reach yongde's deliver_day -> delivered, yongde gains visibility
    engine.world.day = dispatch.deliver_day
    due = engine._process_courier_arrivals(spawn_background=False)
    assert len(due) == 1
    assert "yongde" in entry.visible_to
    assert engine.world.pending_dispatches == []


def test_tianyi_store_sqlite_fts_and_weather_delay(tmp_path: Path):
    engine = GameEngine(saves_dir=tmp_path, llm_client=SmartMockLLM())
    hits = engine.store.search_events("德清", location="浙江", limit=5)
    assert len(hits) >= 1
    assert any("德清" in h["summary"] or h["location"] == "浙江" for h in hits)

    rels = engine.store.query_relations("yongde")
    assert len(rels) >= 1

    # Severe road condition adds courier delay
    engine.world.tianyi_provinces["浙江"].road_status = "驿道泥泞"
    engine.store.upsert_province(engine.world.tianyi_provinces["浙江"])
    assert engine.store.get_weather_courier_delay("浙江") == 2


def test_political_feasibility_constraint_blocks_land_reform(tmp_path: Path):
    engine = GameEngine(saves_dir=tmp_path, llm_client=SmartMockLLM())

    async def _run():
        engine.issue_public_edict("crackdown", custom_text="立刻在全国推行土地革命，均分田地！", spawn_background=True)
        await asyncio.gather(*list(engine._tasks))

    asyncio.run(_run())
    assert any(e.feasibility == "制度不可行" for e in engine.world.tianyi_ledger)


def test_tianyi_store_full_sync_across_all_ledger_writes(tmp_path: Path):
    engine = GameEngine(saves_dir=tmp_path, llm_client=SmartMockLLM())
    engine.audit_memorial("M-001")
    engine.summon_to_capital("yongde", spawn_background=False)
    engine.start_court(["fuheng", "liutongxun"], "核查浙苏谣言")
    engine.court_decree("fuheng", "praise", spawn_background=False)
    engine.close_court(spawn_background=False)

    cur = engine.store.conn.cursor()
    sql_ids = {r["id"] for r in cur.execute("SELECT id FROM events").fetchall()}
    world_ids = {e.id for e in engine.world.tianyi_ledger}
    assert world_ids.issubset(sql_ids)


def test_official_and_location_dossiers_firewall_and_counties(tmp_path: Path):
    engine = GameEngine(saves_dir=tmp_path, llm_client=SmartMockLLM())
    assert len(engine.world.officials) == 15
    assert "deqing" in engine.world.counties

    app = create_app(engine=engine)
    client = TestClient(app)

    r_off = client.get("/api/dossier/official/yongde")
    assert r_off.status_code == 200
    d_off = r_off.json()
    assert d_off["official"]["name"] == "永德"
    assert d_off["official"]["county"] == "仁和县"
    assert "historical_bio" in d_off["official"] and len(d_off["official"]["historical_bio"]) > 10
    assert "private_secrets" not in d_off["official"]
    assert "memory" not in d_off["official"]

    r_loc = client.get("/api/dossier/location/浙江?county=deqing")
    assert r_loc.status_code == 200
    d_loc = r_loc.json()
    assert d_loc["selected_county"]["name"] == "德清县"
    assert any(o["id"] == "ruan_chenglin" for o in d_loc["officials"])
    assert len(d_loc["counties"]) >= 2


def test_zero_placeholders_across_world_data_and_counties(tmp_path: Path):
    engine = GameEngine(saves_dir=tmp_path, llm_client=SmartMockLLM())
    # All 15 officials must have full-length 1768 biographies, souls, secrets, relationships, and Day-1 known events
    assert len(engine.world.officials) == 15
    for oid, off in engine.world.officials.items():
        assert len(off.historical_bio) >= 195, f"{oid} historical_bio too short: {len(off.historical_bio)}"
        assert len(off.soul) >= 75, f"{oid} soul too short"
        assert len(off.private_secrets) >= 2, f"{oid} missing private_secrets"
        assert len(off.memory) >= 2, f"{oid} missing memory"
        assert len(off.relationships) >= 3, f"{oid} missing relationships"
        assert off.self_address in ("奴才", "微臣"), f"{oid} invalid self_address"
        if off.superior_id:
            assert off.superior_id in engine.world.officials, f"{oid} unknown superior_id"
        dossier = engine.get_official_dossier(oid)
        if oid == "xu_shu":
            assert len(dossier["known_events"]) == 0, "xu_shu un-memorialized event leaked to Emperor"
        elif oid == "zhao_you":
            assert all(e["id"] != "TY-INIT-14" for e in dossier["known_events"])
        else:
            assert len(dossier["known_events"]) >= 1, f"{oid} has 0 Day-1 known events"
        assert len(off.emperor_dossier_bio) >= 60, f"{oid} emperor_dossier_bio too short"
        assert dossier["official"]["self_address"] == off.self_address
        assert len(dossier["official"]["relationships"]) >= 1

    # Empire Compendium & Qianlong's biography
    ec = engine.world.empire_compendium
    assert len(ec.emperor_bio) >= 250
    assert len(ec.dynasty_context) >= 250
    assert len(ec.national_economy) >= 120
    assert len(ec.emperor_relationships) >= 6
    assert "反清复明" in ec.prompt_brief and "明瑞" in ec.prompt_brief

    # Both official and court contexts inject 1768 consensus, economy, self_address, physical resources & county bio
    off_ctx = ContextAssembler.build_official_context(engine.world, "ruan_chenglin", "测试")
    assert "微臣" in off_ctx["system_prompt"]
    assert "6800 万两" in off_ctx["system_prompt"]
    assert "湖州府德清县" in off_ctx["system_prompt"]
    assert "水门石桥" in off_ctx["system_prompt"]
    court_ctx = ContextAssembler.build_court_context(
        engine.world, "fuheng", ["fuheng", "liutongxun"], [], [], "议反清复明风闻"
    )
    assert "反清复明" in court_ctx["system_prompt"] and "明瑞" in court_ctx["system_prompt"]
    assert "奴才" in court_ctx["system_prompt"] and "6800 万两" in court_ctx["system_prompt"]

    # Empire dossier API & province_bio preservation across updates
    client = TestClient(create_app(engine=engine))
    r_emp = client.get("/api/dossier/empire")
    assert r_emp.status_code == 200
    emp_comp = r_emp.json()["compendium"]
    assert "爱新觉罗" in emp_comp["emperor_bio"]
    assert "六千八百万两" in emp_comp["national_economy"]
    assert "傅恒" in emp_comp["emperor_relationships"]

    for pname, pimp in engine.world.emperor_provinces.items():
        assert len(pimp.province_bio) >= 70, f"{pname} province_bio too short"
    orig_zj_bio = engine.world.emperor_provinces["浙江"].province_bio
    engine._update_emperor_province("浙江", "测试标签", "测试摘要")
    assert engine.world.emperor_provinces["浙江"].province_bio == orig_zj_bio

    # All 6 provinces have differentiated resources
    silvers = {p.silver_taels for p in engine.world.tianyi_provinces.values()}
    assert len(silvers) == 6

    # All 10 counties have valid coordinates and rich gazetteer bios
    assert len(engine.world.counties) == 10
    for cid, c in engine.world.counties.items():
        assert 5 <= c.x <= 95 and 5 <= c.y <= 95, f"{cid} coords invalid"
        assert len(c.gazetteer_bio) >= 45, f"{cid} gazetteer_bio too short"

    # Every routine_pool entry has registered author_id, province, and county
    for r in engine._routine_pool:
        assert r.get("author_id") in engine.world.officials
        assert r.get("province") in engine.world.tianyi_provinces
        assert r.get("county")


def test_emperor_anti_omniscience_and_postgame_tianyi_reveal(tmp_path: Path) -> None:
    """Emperor dossiers never leak private scheming or spoilers; full Tianyi opens only after conclude."""
    engine = GameEngine(saves_dir=tmp_path, llm_client=SmartMockLLM())
    client = TestClient(create_app(engine=engine))

    # 1. Official dossier firewall (Yongde)
    r_yd = client.get("/api/dossier/official/yongde")
    assert r_yd.status_code == 200
    yd_text = r_yd.text
    for leaked in ("抛出去顶罪", "恨透了", "惶惧失措", "严催杭湖", "严饬德清", "粉饰太平"):
        assert leaked not in yd_text, f"Yongde dossier leaked private thought: {leaked}"
    assert "内廷笔帖式" in yd_text
    assert "直属下属" in yd_text

    # Agent prompt still retains Yongde's private secrets, inner relationships & full bio
    yd_ctx = ContextAssembler.build_official_context(engine.world, "yongde", "测试")
    assert "抛出去顶罪" in yd_ctx["system_prompt"]
    assert "惶惧失措" in yd_ctx["system_prompt"]

    # 2. Location dossier firewall (Zhejiang & Shandong)
    r_zj = client.get("/api/dossier/location/浙江")
    assert r_zj.status_code == 200
    for leaked in ("严压不报", "殴毙游僧", "进退失据"):
        assert leaked not in r_zj.text

    r_sd = client.get("/api/dossier/location/山东")
    assert r_sd.status_code == 200
    for leaked in ("动辄用刑", "屈打成招", "如获至宝"):
        assert leaked not in r_sd.text

    # 3. Post-game Tianyi reveal is locked before /api/conclude
    r_locked = client.get("/api/tianyi/reveal")
    assert r_locked.status_code == 403

    # Conclude game -> unlocks full Tianyi ledger, ground truth & official secrets
    r_end = client.post("/api/conclude")
    assert r_end.status_code == 200
    r_open = client.get("/api/tianyi/reveal")
    assert r_open.status_code == 200
    rev = r_open.json()
    assert len(rev["provinces"]) == 6
    ledger_ids = {e["id"] for e in rev["ledger"]}
    assert "TY-INIT-02" in ledger_ids and "TY-INIT-03" in ledger_ids
    yd_rev = next(o for o in rev["officials"] if o["id"] == "yongde")
    assert any("抛出去顶罪" in r["note"] for r in yd_rev["relationships"])
    assert len(yd_rev["private_secrets"]) >= 2


def test_historical_postal_cycle_batching_and_anti_groveling(tmp_path: Path) -> None:
    """Provincial replies follow historical post-road distance, batch in-transit orders, and forbid groveling."""
    import asyncio
    from internal.engine.models import estimate_roundtrip_days

    d_cap = estimate_roundtrip_days("直隶", in_capital=True)
    d_zl = estimate_roundtrip_days("直隶", in_capital=False)
    d_sd = estimate_roundtrip_days("山东", in_capital=False)
    d_js = estimate_roundtrip_days("江苏", in_capital=False)
    d_zj = estimate_roundtrip_days("浙江", in_capital=False)
    d_yn = estimate_roundtrip_days("云南", in_capital=False)
    assert d_cap == 0 < d_zl < d_sd < d_js < d_zj < d_yn
    assert estimate_roundtrip_days("浙江", weather_delay=2) == d_zj + 2

    engine = GameEngine(saves_dir=tmp_path, llm_client=SmartMockLLM())

    # Anti-groveling & dynamic distance injected into provincial official prompt
    yd_ctx = ContextAssembler.build_official_context(engine.world, "yongde", "严查德清案")
    assert "3100 华里" in yd_ctx["system_prompt"]
    assert "严禁" in yd_ctx["system_prompt"] and "实质" in yd_ctx["user_prompt"]

    async def _run() -> None:
        # Rescript yongde (M-001) + copy in-capital fuheng: neither wakes at 0-day! fuheng >= day+1, yongde >= 18
        m_count_before = len(engine.world.memorials)
        engine.submit_rescript("M-001", "着即彻查德清实情！", forward_to_ids=["fuheng"], spawn_background=True)
        await asyncio.gather(*list(engine._tasks))

        assert len(engine.world.memorials) == m_count_before
        fu_dispatches = [d for d in engine.world.pending_dispatches if d.target_official_id == "fuheng"]
        yd_dispatches = [d for d in engine.world.pending_dispatches if d.target_official_id == "yongde"]
        assert len(fu_dispatches) == 1 and fu_dispatches[0].deliver_day >= 2
        assert len(yd_dispatches) == 1 and yd_dispatches[0].deliver_day >= 18

        # Advance clock to fuheng's deliver_day -> fuheng replies; yongde remains in transit
        engine._advance_clock(fu_dispatches[0].deliver_day - engine.world.day, spawn_background=True)
        await asyncio.gather(*list(engine._tasks))
        assert len(engine.world.memorials) == m_count_before + 1
        assert engine.world.memorials[0].author_id == "fuheng"

        # Second rescript to yongde while in transit merges into the SAME dispatch instead of duplicating
        engine._enqueue_or_wake(["yongde"], "再催核查仁和游僧", ledger_entry_id="TY-MERGE-TEST", respect_distance=True)
        yd_dispatches_after = [d for d in engine.world.pending_dispatches if d.target_official_id == "yongde"]
        assert len(yd_dispatches_after) == 1
        assert "再催核查仁和游僧" in yd_dispatches_after[0].summary

    asyncio.run(_run())


def test_1768_history_archive_has_real_1768_entries_and_no_yongzheng_funeral() -> None:
    """Rebuilt 1768 chronicle and SQLite archive must contain real 1768 records, not 1735 Yongzheng funeral."""
    import json
    import sqlite3

    chronicle_path = Path("data/chronicle_1768.json")
    db_path = Path("data/history_archive.db")
    chronicle_text = chronicle_path.read_text(encoding="utf-8")
    assert "梓宫" not in chronicle_text
    chronicle = json.loads(chronicle_text)
    assert len(chronicle.get("五月", [])) > 0
    assert len(chronicle.get("七月", [])) > 0

    conn = sqlite3.connect(str(db_path))
    try:
        funeral_cnt = conn.execute("SELECT COUNT(*) FROM passages WHERE content LIKE '%梓宫%'").fetchone()[0]
        soul_cnt = conn.execute(
            "SELECT COUNT(*) FROM passages WHERE content LIKE '%割辫%' OR content LIKE '%叫魂%' OR content LIKE '%翦辫%'"
        ).fetchone()[0]
        assert funeral_cnt == 0
        assert soul_cnt >= 20
    finally:
        conn.close()


def test_player_view_strips_unaudited_raw_evidence_and_baoding_capital_flag(tmp_path: Path) -> None:
    """get_player_view() strips un-audited raw_evidence; only Beijing court officials start in_capital."""
    engine = GameEngine(saves_dir=tmp_path, llm_client=SmartMockLLM())

    assert engine.world.officials["fang_guancheng"].in_capital is False
    assert engine.world.officials["aligun"].in_capital is False
    for cid in ("fuheng", "liutongxun", "zhao_you"):
        assert engine.world.officials[cid].in_capital is True

    view = engine.get_player_view()
    m001 = next(m for m in view["memorials"] if m["id"] == "M-001")
    assert m001["raw_evidence_unlocked"] is False
    assert m001["raw_evidence"] == ""
    assert m001["classical_raw_evidence"] == ""

    engine.audit_memorial("M-001")
    view_after = engine.get_player_view()
    m001_after = next(m for m in view_after["memorials"] if m["id"] == "M-001")
    assert m001_after["raw_evidence_unlocked"] is True
    assert len(m001_after["raw_evidence"]) > 0


def test_tianyi_ledger_untruncated_and_enriched_reveal(tmp_path: Path) -> None:
    """Tianyi ledger retains >50 entries and get_tianyi_reveal() returns structured comparison & metrics."""
    import asyncio
    from internal.engine.tianyi import TianyiEngine

    engine = GameEngine(saves_dir=tmp_path, llm_client=SmartMockLLM())
    tianyi = TianyiEngine()
    patch = {
        "entries": [
            {
                "actor": "永德",
                "location": "浙江",
                "summary": f"第{i}桩暗箱查办记录",
                "visible_to": ["yongde"],
                "notify_agents": [],
                "feasibility": "可行落地",
            }
            for i in range(60)
        ]
    }
    tianyi._apply_patch(engine.world, patch, allow_notify=False)
    assert len(engine.world.tianyi_ledger) > 60

    asyncio.run(engine.conclude_campaign())
    rev = engine.get_tianyi_reveal()
    assert "summary_metrics" in rev
    assert rev["summary_metrics"]["days"] == engine.world.day
    assert rev["summary_metrics"]["hidden_events"] >= 60
    assert len(rev["deception_comparisons"]) >= 1
    assert any(c["id"] == "M-001" and c["audited"] is False for c in rev["deception_comparisons"])
    assert all("perceived_status" in p for p in rev["provinces"])
    assert all("career_status" in o and "memory" in o for o in rev["officials"])


def test_dismissed_official_can_still_be_compelled_to_reply(tmp_path: Path) -> None:
    """Dismissed (革职拿问) officials can still receive an imperial rescript and reply once scheduled day arrives."""
    import asyncio

    engine = GameEngine(saves_dir=tmp_path, llm_client=SmartMockLLM())
    engine.world.officials["fuheng"].career_status = "革职拿问"
    before = len(engine.world.memorials)

    async def _run() -> None:
        engine.submit_rescript("M-001", "着傅恒戴罪回奏！", forward_to_ids=["fuheng"], spawn_background=True)
        await asyncio.gather(*list(engine._tasks))
        fu_d = next(d for d in engine.world.pending_dispatches if d.target_official_id == "fuheng")
        assert fu_d.deliver_day >= 2
        engine._advance_clock(fu_d.deliver_day - engine.world.day, spawn_background=True)
        await asyncio.gather(*list(engine._tasks))

    asyncio.run(_run())
    assert len(engine.world.memorials) == before + 1
    assert engine.world.memorials[0].author_id == "fuheng"


def test_llm_http_error_formatting() -> None:
    """AsyncLLMClient._format_http_error formats 402/401 errors with Chinese guidance and provider message."""
    import httpx
    from internal.engine.llm_async import AsyncLLMClient

    req = httpx.Request("POST", "https://opencode.ai/inference/openai/v1/chat/completions")
    resp_402 = httpx.Response(
        402,
        json={"error": {"message": "Insufficient credits"}},
        request=req,
    )
    msg_402 = AsyncLLMClient._format_http_error(resp_402)
    assert "402" in msg_402
    assert "余额不足" in msg_402
    assert "Insufficient credits" in msg_402

    resp_401 = httpx.Response(401, text="Invalid token", request=req)
    msg_401 = AsyncLLMClient._format_http_error(resp_401)
    assert "401" in msg_401
    assert "密钥无效" in msg_401
    assert "Invalid token" in msg_401


def test_archive_memorial_and_passive_rescript_no_spam(tmp_path: Path) -> None:
    """Archiving (留中存案) or passive '览' without forwarding does not force-wake or spam replies."""
    import asyncio
    from fastapi.testclient import TestClient
    from app.web_server import create_app

    engine = GameEngine(saves_dir=tmp_path, llm_client=SmartMockLLM())

    async def _run_passive() -> None:
        before = len(engine.world.memorials)
        engine.submit_rescript("M-001", "览", forward_to_ids=[], spawn_background=True)
        await asyncio.gather(*list(engine._tasks))
        assert len(engine.world.memorials) == before
        assert not any(d.target_official_id == "yongde" for d in engine.world.pending_dispatches)

    asyncio.run(_run_passive())

    app = create_app(engine=engine)
    client = TestClient(app)
    r_arch = client.post("/api/memorials/M-002/archive")
    assert r_arch.status_code == 200
    payload = r_arch.json()
    assert payload["memorial"]["status"] == "archived"
    assert payload["memorial"]["rescript"] is None
    assert not any(d.target_official_id == "funihan" for d in engine.world.pending_dispatches)


def test_rank_jurisdiction_grounding_and_scheduled_events_parallel(tmp_path: Path) -> None:
    """Rank-appropriate office scope is injected, scheduled_events are hidden from player, and materialize in parallel."""
    from internal.engine.models import ScheduledWorldEvent

    engine = GameEngine(saves_dir=tmp_path, llm_client=SmartMockLLM())
    fu_ctx = ContextAssembler.build_official_context(engine.world, "fuheng", "议处大案")
    rc_ctx = ContextAssembler.build_official_context(engine.world, "ruan_chenglin", "核查口供")
    assert "军机处领班" in fu_ctx["system_prompt"]
    assert "军机处值房私下议事记录" in fu_ctx["user_prompt"]
    assert "七品亲民知县" in rc_ctx["system_prompt"]
    assert "本县大牢原始审讯笔录" in rc_ctx["user_prompt"]

    engine.world.scheduled_events.append(
        ScheduledWorldEvent(
            id="SE-001",
            trigger_day=3,
            location="山东",
            actor="富尼汉",
            summary="数日前京师密札抵鲁，富尼汉密令王楷暗解人犯。",
            visible_to=["funihan", "wang_kai"],
            notify_agents=[],
        )
    )
    view = engine.get_player_view()
    assert "scheduled_events" not in view

    engine._advance_clock(2, reason="驿程并行到期", spawn_background=False)
    assert engine.world.day == 3
    assert len(engine.world.scheduled_events) == 0
    assert any("京师密札抵鲁" in e.summary for e in engine.world.tianyi_ledger)


def test_tianyi_auto_advance_when_desk_clear(tmp_path: Path) -> None:
    """When all memorials are cleared and an imminent dispatch is due within 1-3 days, Tianyi auto-advances time."""
    engine = GameEngine(saves_dir=tmp_path, llm_client=SmartMockLLM())
    for m in engine.world.memorials:
        m.status = "archived"

    engine._enqueue_or_wake(["fuheng"], "拟定廷寄方略", respect_distance=True, delay_overrides={"fuheng": 2})
    assert engine.world.day == 1
    advanced = engine._maybe_auto_advance(tianyi_days=0, tianyi_reason="御案已清，候军机处拟旨", spawn_background=False)
    assert advanced == 2
    assert engine.world.day == 3
    assert len(engine.world.pending_dispatches) == 0


def test_silent_tianyi_actions_without_memorial(tmp_path: Path) -> None:
    """Officials can submit <TIANYI_ACTION> + <NO_MEMORIAL/> without creating a memorial."""
    engine = GameEngine(saves_dir=tmp_path, llm_client=SmartMockLLM())
    before = len(engine.world.memorials)
    raw = (
        "<TIANYI_ACTION>给富尼汉写密信：暂缓起解蔡廷章，候东昌覆供核对</TIANYI_ACTION>\n"
        "<NO_MEMORIAL/>\n"
        "<MEMORY_NOTE>已密信富尼汉暂缓起解</MEMORY_NOTE>"
    )
    memorial, actions = engine._ingest_official_output("fuheng", raw)
    assert memorial is None
    assert len(engine.world.memorials) == before
    assert actions == ["给富尼汉写密信：暂缓起解蔡廷章，候东昌覆供核对"]
    assert any("已密信富尼汉暂缓起解" in m for m in engine.world.officials["fuheng"].memory)


def test_composable_memorial_and_multiple_tianyi_actions(tmp_path: Path) -> None:
    """Officials can combine <SEND_MEMORIAL> with multiple <TIANYI_ACTION> tags in one turn."""
    engine = GameEngine(saves_dir=tmp_path, llm_client=SmartMockLLM())
    raw = (
        "<TIANYI_ACTION>在军机处密会刘统勋统一对滇饷口径</TIANYI_ACTION>\n"
        "<TIANYI_ACTION>密函户部堂官先核湖广协饷底册</TIANYI_ACTION>\n"
        "<SEND_MEMORIAL>\n"
        "  <CHANNEL>密折</CHANNEL>\n"
        "  <TITLE>军机处核议滇饷事宜折</TITLE>\n"
        "  <CLASSICAL_TITLE>军机处核议滇饷事宜折</CLASSICAL_TITLE>\n"
        "  <IMPRESSION_TAG>核议军饷</IMPRESSION_TAG>\n"
        "  <CONTENT>奴才傅恒谨奏：臣等已在军机处核对滇省协饷底册，拟分批催解湖广米石。</CONTENT>\n"
        "  <CLASSICAL_CONTENT>奴才傅恒谨奏：臣等已核滇省协饷底册，拟分批催解。</CLASSICAL_CONTENT>\n"
        "  <RAW_EVIDENCE>军机处值房私下议定，先保滇西秋后进兵，暂压江南杂案。</RAW_EVIDENCE>\n"
        "  <CLASSICAL_RAW_EVIDENCE>军机值房私议先保滇西军需。</CLASSICAL_RAW_EVIDENCE>\n"
        "</SEND_MEMORIAL>\n"
        "<MEMORY_NOTE>已奏请分批核解滇饷</MEMORY_NOTE>"
    )
    memorial, actions = engine._ingest_official_output("fuheng", raw)
    assert memorial is not None
    assert memorial.title == "军机处核议滇饷事宜折"
    assert memorial.channel == "密折"
    assert len(actions) == 2
    assert "密会刘统勋" in actions[0]
    assert "密函户部堂官" in actions[1]


def test_secret_letter_via_tianyi_injects_into_recipient_context_on_arrival(tmp_path: Path) -> None:
    """A delayed secret letter scheduled by Tianyi injects into recipient's L2_private ONLY after arrival."""
    from internal.engine.models import ScheduledWorldEvent

    engine = GameEngine(saves_dir=tmp_path, llm_client=SmartMockLLM())
    secret_text = "【傅恒密信】蔡廷章供词尚有疑点，暂泊聊城勿急解京。"
    engine.world.scheduled_events.append(
        ScheduledWorldEvent(
            id="SE-LETTER-1",
            trigger_day=7,
            location="山东",
            actor="傅恒",
            summary=secret_text,
            visible_to=["fuheng", "funihan"],
            notify_agents=[],
        )
    )

    # Before Day 7: neither funihan nor yongde nor player sees the secret letter
    ctx_before = ContextAssembler.build_official_context(engine.world, "funihan", "例行核查")
    assert secret_text not in ctx_before["debug_layers"]["L2_private"]

    # Advance 6 days -> Day 7: letter arrives and injects into funihan's L2_private ONLY
    engine._advance_clock(6, reason="京师密信抵鲁", spawn_background=False)
    assert engine.world.day == 7

    ctx_funihan = ContextAssembler.build_official_context(engine.world, "funihan", "拆阅密信")
    ctx_yongde = ContextAssembler.build_official_context(engine.world, "yongde", "例行核查")
    assert secret_text in ctx_funihan["debug_layers"]["L2_private"]
    assert secret_text not in ctx_yongde["debug_layers"]["L2_private"]
    assert "scheduled_events" not in engine.get_player_view()


def test_historical_fixes_in_world_1768() -> None:
    """Verify Pillar 1 historical & persona fixes in data/world_1768.json."""
    import json

    raw_text = Path("data/world_1768.json").read_text(encoding="utf-8")
    assert "尚玉石" not in raw_text
    assert "天地会" not in raw_text
    assert "永琪新薨" not in raw_text
    assert "木邦" not in raw_text
    assert "定边右副将军" not in raw_text

    w = json.loads(raw_text)
    assert "吴东明反手扭禀" in w["officials"]["ruan_chenglin"]["soul"]
    assert "笔帖式" not in w["officials"]["ruan_chenglin"]["soul"]
    assert "奴才" not in w["routine_pool"][4]["content"]
    assert "堂兄" in w["officials"]["gaojin"]["emperor_dossier_bio"]
    assert w["officials"]["aligun"]["title"] == "副将军·督办滇省军务"
    assert "小猛育" in w["empire_compendium"]["prompt_brief"]


def test_tianyi_four_primitives_and_any_entity_attributes(tmp_path: Path) -> None:
    """Test set_attribute (province/county/official/empire, overwrite/clear), emit_event, wake_actor, advance_clock."""
    import asyncio
    from internal.engine.tianyi import TianyiEngine

    engine = GameEngine(saves_dir=tmp_path, llm_client=SmartMockLLM())
    tianyi = TianyiEngine(store=engine.store)

    patch = {
        "tool_calls": [
            {"tool": "set_attribute", "target_type": "province", "target_id": "浙江", "key": "运河水势", "value": "梅雨涨水三尺"},
            {"tool": "set_attribute", "target_type": "county", "target_id": "deqing", "key": "大牢现状", "value": "李阿二脚踝溃烂"},
            {"tool": "set_attribute", "target_type": "official", "target_id": "yongde", "key": "心境", "value": "惊惶失措"},
            {"tool": "set_attribute", "target_type": "empire", "target_id": "empire", "key": "朝局风向", "value": "严查戒备"},
            {"tool": "emit_event", "location": "山东", "actor": "傅恒", "summary": "密札六日后抵鲁", "visible_to": ["fuheng", "funihan"], "delay_days": 6, "attribute_updates": [{"target_type": "county", "target_id": "liaocheng", "key": "案犯动向", "value": "暂缓起解"}]},
            {"tool": "wake_actor", "official_id": "fuheng", "delay_days": 2, "reason": "军机拟旨"},
            {"tool": "advance_clock", "days": 1, "reason": "候旨"},
        ],
        # Legacy entries should NOT double-execute when tool_calls is present
        "entries": [{"location": "天下", "actor": "重复", "summary": "不应被重复执行", "visible_to": ["ALL"]}],
    }

    res = tianyi._apply_patch(engine.world, patch, allow_notify=True)
    assert res.advance_days == 1
    assert res.advance_reason == "候旨"
    assert len(res.scheduled_dispatches) == 1 and res.scheduled_dispatches[0]["official_id"] == "fuheng"
    assert not any("不应被重复执行" in e.summary for e in engine.world.tianyi_ledger)

    # Immediate attributes applied & mounted in ContextAssembler, stripped from player view
    assert engine.world.tianyi_provinces["浙江"].attributes["运河水势"] == "梅雨涨水三尺"
    assert engine.world.counties["deqing"].attributes["大牢现状"] == "李阿二脚踝溃烂"
    assert engine.world.officials["yongde"].attributes["心境"] == "惊惶失措"
    assert engine.world.attributes["朝局风向"] == "严查戒备"

    yd_ctx = ContextAssembler.build_official_context(engine.world, "yongde", "核查")
    rc_ctx = ContextAssembler.build_official_context(engine.world, "ruan_chenglin", "核查")
    assert "梅雨涨水三尺" in yd_ctx["debug_layers"]["L1_identity"]
    assert "惊惶失措" in yd_ctx["debug_layers"]["L2_private"]
    assert "李阿二脚踝溃烂" in rc_ctx["debug_layers"]["L1_identity"]

    view = engine.get_player_view()
    assert "attributes" not in view
    assert view["officials"]["yongde"]["attributes"] == {}
    assert view["counties"]["deqing"]["attributes"] == {}

    # Clear an attribute with value=None
    tianyi.apply_attribute_update(engine.world, "official", "yongde", "心境", None)
    assert "心境" not in engine.world.officials["yongde"].attributes

    # Advance 6 days -> delayed emit_event + attribute_updates materialize
    engine._advance_clock(6, spawn_background=False)
    assert engine.world.counties["liaocheng"].attributes["案犯动向"] == "暂缓起解"

    # Post-game reveal exposes all attributes
    asyncio.run(engine.conclude_campaign())
    rev = engine.get_tianyi_reveal()
    assert rev["empire_attributes"]["朝局风向"] == "严查戒备"


def test_excess_dispatches_not_dropped_and_save_load_seq_preserved(tmp_path: Path) -> None:
    """Excess due dispatches (>3) stay queued instead of dropped; save/load preserves ID sequences."""
    import asyncio

    engine = GameEngine(saves_dir=tmp_path, llm_client=SmartMockLLM())
    engine._enqueue_or_wake(
        ["fuheng", "liutongxun", "zhao_you", "yongde"],
        "并行测试",
        respect_distance=True,
    )
    for d in engine.world.pending_dispatches:
        d.deliver_day = 2
    engine.world.day = 2

    async def _run() -> None:
        due_batch = engine._process_courier_arrivals(spawn_background=True)
        assert len(due_batch) == 3
        assert len(engine.world.pending_dispatches) == 1
        for t in list(engine._tasks):
            t.cancel()
        engine._tasks.clear()

    asyncio.run(_run())

    saved_entry_seq = engine._next_entry_seq
    saved_ty_seq = engine.tianyi._seq
    engine.save_game("seq_test")

    engine2 = GameEngine(saves_dir=tmp_path, llm_client=SmartMockLLM())
    engine2.load_game("seq_test")
    assert engine2._next_entry_seq == saved_entry_seq
    assert engine2.tianyi._seq == saved_ty_seq


def test_audit_discovery_preserved_and_capital_province_isolation(tmp_path: Path) -> None:
    """Audit '密查有异' is not overwritten by routine memorials; capital officials don't get Zhili ground truth."""
    engine = GameEngine(saves_dir=tmp_path, llm_client=SmartMockLLM())
    engine.audit_memorial("M-001")
    assert engine.world.emperor_provinces["浙江"].status_tag == "密查有异"

    engine._update_emperor_province("浙江", "常政急递", "常规奏报", preserve_audit=True)
    assert engine.world.emperor_provinces["浙江"].status_tag == "密查有异"

    fu_ctx = ContextAssembler.build_official_context(engine.world, "fuheng", "议政")
    yd_ctx = ContextAssembler.build_official_context(engine.world, "yongde", "议政")
    assert "保定、河间官道" not in fu_ctx["debug_layers"]["L1_identity"]
    assert "中枢视野" in fu_ctx["debug_layers"]["L1_identity"]
    assert "驻地县情方志" not in yd_ctx["debug_layers"]["L1_identity"]
