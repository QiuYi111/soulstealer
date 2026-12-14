"""Tianyi (天意) World Engine: Creator/Arbiter over the unified Tianyi Ledger Event Bus."""

from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional

from internal.engine.history_archive import HistoryArchive
from internal.engine.models import (
    TianyiEntry,
    WorldState,
)
from internal.engine.tianyi_store import TianyiStore


def _extract_json_obj(raw: str) -> Dict[str, Any]:
    cleaned = raw.strip()
    if "```" in cleaned:
        cleaned = re.sub(r"```(?:json)?", "", cleaned).replace("```", "").strip()
    s = cleaned.find("{")
    e = cleaned.rfind("}")
    if s != -1 and e != -1:
        try:
            obj = json.loads(cleaned[s : e + 1])
            if isinstance(obj, dict):
                return obj
        except json.JSONDecodeError:
            pass
    return {}


class TianyiEngine:
    """The world arbiter LLM backed by 1768 historical archives and the Tianyi Ledger."""

    def __init__(self, archive: HistoryArchive | None = None, store: Optional[TianyiStore] = None):
        self.archive = archive or HistoryArchive()
        self.store = store
        self._seq = 10

    def _next_id(self) -> str:
        self._seq += 1
        return f"TY-{self._seq:03d}"

    def _build_world_snapshot(
        self,
        world: WorldState,
        query_hint: str = "",
        location_hint: Optional[str] = None,
    ) -> str:
        prov_lines = [
            (
                f"- {p.name} | 天气：{p.weather} | 驿道：{p.road_status} | "
                f"库银：{p.silver_taels}两 | 仓粮：{p.grain_shi}石 | 兵备：{p.garrison} | "
                f"实况：{p.ground_truth} | 流言：{', '.join(p.active_rumors) or '无'}"
            )
            for p in world.tianyi_provinces.values()
        ]
        off_lines = [
            f"- {o.id} ({o.name}, {o.title}, 驻地:{o.province}, {'在京' if o.in_capital else '在外'}, 状态:{o.career_status})"
            for o in world.officials.values()
        ]
        recent_ledger = [
            f"- [{e.id}][{e.date_label}][{e.location}][{e.feasibility}] {e.actor}：{e.summary} (可见:{','.join(e.visible_to)})"
            for e in reversed(world.tianyi_ledger[:14])
        ]
        indexed_block = ""
        if self.store and query_hint:
            hits = self.store.search_events(query_hint, location=location_hint, limit=6)
            hit_lines = [
                f"- [{h['id']}][{h['date_label']}][{h['location']}] {h['summary']}"
                for h in hits
            ]
            if hit_lines:
                indexed_block = "\n\n【数据库检索到的历史关联前情】\n" + "\n".join(hit_lines)

        compendium = world.empire_compendium.prompt_brief.strip()
        return (
            f"当前时间：{world.date_label}（第 {world.day} 日） | 户部库银：{world.treasury_silver_wan} 万两 | 在途驿报：{len(world.pending_dispatches)} 份\n"
            + (f"{compendium}\n\n" if compendium else "")
            + "【各省物理天时、钱粮兵备与民间实况】\n" + "\n".join(prov_lines) + "\n\n"
            "【在朝与封疆官员】\n" + "\n".join(off_lines) + "\n\n"
            "【《天意簿》近期记录】\n" + "\n".join(recent_ledger) + indexed_block
        )

    def _build_archive_context(self, world: WorldState, query_text: str) -> str:
        month_chron = self.archive.get_month_chronicle(world.date_label)
        passages = self.archive.search(query_text, limit=3)
        p_lines = [f"- [{p['source']}] {p['content']}" for p in passages] or ["（无额外检索条目）"]
        return (
            f"【乾隆三十三年当月实录天时与史实】\n{month_chron}\n\n"
            f"【相关清代一手史料检索】\n" + "\n".join(p_lines)
        )

    async def adjudicate_event(
        self,
        world: WorldState,
        llm: Any,
        trigger_entry: TianyiEntry,
        chain_depth: int = 0,
    ) -> List[str]:
        """Adjudicate an event (imperial order or official secret action) into world consequences.

        Returns list of official_ids to wake up (empty if chain_depth >= 1 to prevent loops).
        """
        snapshot = self._build_world_snapshot(world, query_hint=trigger_entry.summary, location_hint=trigger_entry.location)
        archive_ctx = self._build_archive_context(world, f"{trigger_entry.location} {trigger_entry.summary}")
        lang_hint = "所有 summary/ground_truth 请使用通俗自然、画面感强的白话。" if world.language_style == "vernacular" else "可使用精炼清代史书文风。"

        system_prompt = (
            "你是《叫魂·乾隆三十三年》的「天意」——这个世界的造物主与客观游戏引擎本身。\n"
            "【三重客观约束（必须严格裁决，绝不放水）】\n"
            "1. **时间与物理信息传播约束**：信息绝不可跨省瞬移；在京议定或颁发的旨意，外省督抚须经驿道与时日传递方可知晓。雨雪涨水会导致驿道泥泞阻滞。\n"
            "2. **物理钱粮与兵力约束**：调兵、赈灾、征缅、大索皆受户部库银、各省存银、常平仓粮与兵力制约；缺银少粮或天气阻路必生现实阻滞，可给出合理的银粮/库银增减与驿道状态变化。\n"
            "3. **1768 清代政治与历史人文约束**：清朝受限于满汉政治格局、宗法礼教、地方士绅、大清律例与时代认知。无论皇帝或官员下达何种指令，若违背时代与制度根基（例如“推行土地革命”、“均分田地”、“废除君主/科举”、“请大英女皇派兵”等），必须判定 `\"feasibility\": \"制度不可行\"`，客观演化为被军机处惊骇压下、地方官阳奉阴违或士绅震动，绝不可强行落地！\n"
            "4. 严格维护信息可见性：某省私下发生的暗箱操作，visible_to 只能填知情者 ID，不能填 \"ALL\"；公开告示/上谕才填 [\"ALL\"]。\n"
            "5. " + lang_hint + "\n"
            "6. 只输出纯 JSON 对象，不要有任何 Markdown 解释文字。"
        )

        allow_notify = chain_depth == 0
        notify_rule = (
            "notify_agents 可填入此次事件直接惊动、需要立刻上折或采取行动的官员 ID（最多 2 个，如 [\"yongde\", \"zhangbao\"]；从上面官员列表选 ID）。"
            if allow_notify
            else "本次属于官员行动的后置落地裁决，notify_agents 必须为空数组 []。"
        )

        user_prompt = (
            f"【当前世界状态（《天意簿》）】\n{snapshot}\n\n"
            f"{archive_ctx}\n\n"
            f"【本次待裁决事件】\n"
            f"发起者：{trigger_entry.actor} | 地点：{trigger_entry.location} | 类型：{trigger_entry.kind}\n"
            f"内容：{trigger_entry.summary}\n\n"
            f"{notify_rule}\n\n"
            "请输出 JSON：\n"
            "{\n"
            '  "entries": [\n'
            '    {"location": "浙江/江苏/山东/直隶/京师/天下", "actor": "民间/军机处/某官", "summary": "实际落地的客观事实（50~100字）", "feasibility": "可行落地 或 制度不可行 或 阳奉阴违", "visible_to": ["ALL"], "notify_agents": []}\n'
            "  ],\n"
            '  "treasury_delta_wan": 0,\n'
            '  "province_updates": {\n'
            '    "省份名": {"weather": "可选", "road_status": "畅通/雨阻缓行/驿道泥泞", "silver_delta": 0, "grain_delta": 0, "ground_truth": "该省最新客观实况", "active_rumors": ["流言1"]}\n'
            "  },\n"
            '  "official_status_updates": {"official_id": "在任/戴罪立功/革职拿问"}\n'
            "}"
        )

        raw = await llm.complete(system_prompt, user_prompt, temperature=0.65)
        patch = _extract_json_obj(raw)
        return self._apply_patch(world, patch, allow_notify=allow_notify)

    async def advance_five_days(self, world: WorldState, llm: Any) -> List[str]:
        """Advance world five days: Tianyi selects weather/disasters from 1768 records & evolves rumors/policies."""
        snapshot = self._build_world_snapshot(world)
        archive_ctx = self._build_archive_context(world, f"{world.date_label} 雨泽 旱 蝗 运河 叫魂")
        lang_hint = "全部使用通俗流畅的白话。" if world.language_style == "vernacular" else "使用精炼清代史书文风。"

        system_prompt = (
            "你是《叫魂·乾隆三十三年》的「天意」（世界造物主与时间推进引擎）。\n"
            "现在光阴推进了五天。请结合乾隆三十三年当月实录天时、当前《天意簿》记录以及各地暗中发生的事，裁决这五天内六省的天气变化、流言演变与新矛盾爆发。\n"
            "注意：\n"
            "1. 必须为六省（浙江、江苏、山东、直隶、湖广、云南）给出符合当月节气与史料底色的天气情况（如梅雨、酷热、旱象、蝗蝻、风潮、滇西瘴雨），天气会影响流民迁移、桥工与征缅军需。\n"
            "2. 如果某个政令（如辟谣告示）与地方官暗中用刑相冲突，或者天气灾异/前线战事引发新变故，请如实演化出具体事件。\n"
            f"3. {lang_hint} 只输出纯 JSON 对象。"
        )

        user_prompt = (
            f"【推进后日期】{world.date_label}（第 {world.day} 日）\n\n"
            f"【当前世界状态】\n{snapshot}\n\n"
            f"{archive_ctx}\n\n"
            "请输出 JSON（包含六省 weather 变化、ground_truth 演变、1~2 条《天意簿》新事件及最多 1~2 个被惊动上折的 notify_agents）：\n"
            "{\n"
            '  "entries": [{"location": "...", "actor": "天时/民间/...", "summary": "...", "visible_to": ["ALL"], "notify_agents": ["yongde"]}],\n'
            '  "province_updates": {\n'
            '    "浙江": {"weather": "...", "ground_truth": "...", "active_rumors": ["..."]},\n'
            '    "江苏": {"weather": "...", "ground_truth": "...", "active_rumors": ["..."]},\n'
            '    "山东": {"weather": "...", "ground_truth": "...", "active_rumors": ["..."]},\n'
            '    "直隶": {"weather": "...", "ground_truth": "...", "active_rumors": ["..."]},\n'
            '    "湖广": {"weather": "...", "ground_truth": "...", "active_rumors": ["..."]},\n'
            '    "云南": {"weather": "...", "ground_truth": "...", "active_rumors": ["..."]}\n'
            "  }\n"
            "}"
        )

        raw = await llm.complete(system_prompt, user_prompt, temperature=0.7)
        patch = _extract_json_obj(raw)
        return self._apply_patch(world, patch, allow_notify=True)

    async def conclude_verdict(self, world: WorldState, llm: Any) -> Dict[str, Any]:
        """Ask Tianyi to write an authentic campaign verdict based on the actual Tianyi Ledger."""
        snapshot = self._build_world_snapshot(world)
        full_ledger_lines = [
            f"- [{e.date_label}][{e.location}] {e.actor}：{e.summary[:120]}"
            for e in reversed(world.tianyi_ledger[:80])
        ]
        lang_hint = "请用自然流畅、有历史剧厚重感的白话撰写。" if world.language_style == "vernacular" else "请仿《清史稿·高宗本纪》史官笔法撰写。"
        system_prompt = (
            "你是《叫魂·乾隆三十三年》的「天意」与执笔史官。\n"
            f"请通读本局真实发生过的全部《天意簿》记录与政令，给出贴合本局真实经过的最终结局判词。{lang_hint}\n"
            "只输出纯 JSON：\n"
            '{"title": "八字以内结局名（如：盛世惊魂 · 及时止损）", "subtitle": "副标题", "verdict": "120~200字的本局真实史官总结"}'
        )
        user_prompt = (
            f"【本局终局时的世局总览】\n{snapshot}\n\n"
            f"【本局完整《天意簿》时序脉络（共 {len(world.tianyi_ledger)} 条）】\n" + "\n".join(full_ledger_lines)
        )
        raw = await llm.complete(system_prompt, user_prompt, temperature=0.6)
        data = _extract_json_obj(raw)

        ending = {
            "id": "tianyi_verdict",
            "title": data.get("title") or "乾隆三十三年 · 大案定谳",
            "subtitle": data.get("subtitle") or "《天意簿》终局实录",
            "verdict": data.get("verdict") or "乾隆三十三年夏，江南剪辫风波经朝廷多方调度与各省拉锯，终于在养心殿御案前落下帷幕。",
            "stats": {
                "days": world.day,
                "date_label": world.date_label,
                "audit_count": world.audit_count,
                "rescript_count": world.rescript_count,
                "confront_count": world.confront_count,
                "memorials_count": len(world.memorials),
                "ledger_entries_count": len(world.tianyi_ledger),
                "dismissed_count": sum(1 for o in world.officials.values() if o.career_status != "在任"),
            },
        }
        world.ending = ending
        return ending

    def _apply_patch(self, world: WorldState, patch: Dict[str, Any], allow_notify: bool) -> List[str]:
        notified: List[str] = []

        for item in patch.get("entries", []) or []:
            if not isinstance(item, dict) or not item.get("summary"):
                continue
            vis = item.get("visible_to") or ["ALL"]
            if not isinstance(vis, list):
                vis = ["ALL"]
            n_agents = item.get("notify_agents") or []
            if not allow_notify or not isinstance(n_agents, list):
                n_agents = []
            valid_notify = [aid for aid in n_agents if aid in world.officials][:2]

            entry = TianyiEntry(
                id=self._next_id(),
                day=world.day,
                date_label=world.date_label,
                kind="world_evolution",
                actor=str(item.get("actor") or "天意"),
                location=str(item.get("location") or "天下"),
                summary=str(item["summary"]).strip(),
                visible_to=[str(x) for x in vis],
                notify_agents=valid_notify,
                feasibility=str(item.get("feasibility") or "可行落地"),
            )
            world.tianyi_ledger.insert(0, entry)
            if self.store:
                self.store.add_event(entry)
            for aid in valid_notify:
                if aid not in notified:
                    notified.append(aid)

        t_delta = patch.get("treasury_delta_wan")
        if isinstance(t_delta, (int, float)) and t_delta != 0:
            world.treasury_silver_wan = max(0, world.treasury_silver_wan + int(t_delta))

        prov_updates = patch.get("province_updates") or {}
        if isinstance(prov_updates, dict):
            for pname, pdata in prov_updates.items():
                if pname not in world.tianyi_provinces or not isinstance(pdata, dict):
                    continue
                target = world.tianyi_provinces[pname]
                if pdata.get("weather"):
                    target.weather = str(pdata["weather"])
                if pdata.get("road_status"):
                    target.road_status = str(pdata["road_status"])
                if isinstance(pdata.get("silver_delta"), (int, float)):
                    target.silver_taels = max(0, target.silver_taels + int(pdata["silver_delta"]))
                if isinstance(pdata.get("grain_delta"), (int, float)):
                    target.grain_shi = max(0, target.grain_shi + int(pdata["grain_delta"]))
                if pdata.get("ground_truth"):
                    target.ground_truth = str(pdata["ground_truth"])
                if isinstance(pdata.get("active_rumors"), list):
                    target.active_rumors = [str(r) for r in pdata["active_rumors"][:5]]
                if self.store:
                    self.store.upsert_province(target)

        off_updates = patch.get("official_status_updates") or {}
        if isinstance(off_updates, dict):
            for oid, st in off_updates.items():
                if oid in world.officials and st in ("在任", "戴罪立功", "革职拿问"):
                    world.officials[oid].career_status = st

        return notified
