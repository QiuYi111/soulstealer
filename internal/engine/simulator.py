"""Unified Tianyi Event-Bus Simulator, persistence, and live court debate manager."""

from __future__ import annotations

import asyncio
import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any, AsyncGenerator, Dict, List, Literal, Optional, Set

from internal.engine.context_manager import ContextAssembler
from internal.engine.llm_async import AsyncLLMClient, get_resource_root, get_user_data_dir
from internal.engine.models import (
    PROVINCE_POST_LI,
    CountyDossier,
    CourierDispatch,
    CourtSessionState,
    CourtTurn,
    EmpireCompendium,
    Memorial,
    OfficialState,
    ProvinceImpression,
    ProvinceTruth,
    TianyiEntry,
    WorldState,
    estimate_roundtrip_days,
)
from internal.engine.tianyi import TianyiEngine
from internal.engine.tianyi_store import TianyiStore


WORLD_DATA_PATH = get_resource_root() / "data" / "world_1768.json"
SAVES_DIR = get_user_data_dir()


def format_qing_date(day: int) -> str:
    """Format simulation day (starting 1768-05-01 lunar) into Qing lunar date label."""
    months = ["五月", "闰五月", "六月", "七月", "八月", "九月", "十月", "十一月", "腊月"]
    zero_based = max(0, day - 1)
    m_idx = min(len(months) - 1, zero_based // 30)
    d_num = (zero_based % 30) + 1
    cn_nums = ["", "一", "二", "三", "四", "五", "六", "七", "八", "九", "十"]

    if d_num <= 10:
        d_str = "初十" if d_num == 10 else f"初{cn_nums[d_num]}"
    elif d_num < 20:
        d_str = f"十{cn_nums[d_num - 10]}"
    elif d_num == 20:
        d_str = "二十"
    elif d_num < 30:
        d_str = f"廿{cn_nums[d_num - 20]}"
    else:
        d_str = "三十"
    return f"乾隆三十三年{months[m_idx]}{d_str}"


def _extract_tag(text: str, tag: str) -> str:
    m = re.search(rf"<{tag}>(.*?)</{tag}>", text, flags=re.DOTALL | re.IGNORECASE)
    return m.group(1).strip() if m else ""


PROVINCE_TRAVEL_DAYS: Dict[str, int] = {
    "直隶": 0,
    "山东": 6,
    "江苏": 10,
    "浙江": 12,
    "湖广": 14,
    "云南": 22,
}

COURIER_DAYS: Dict[str, int] = {
    prov: estimate_roundtrip_days(prov, in_capital=False, urgent=True)
    for prov in PROVINCE_POST_LI
}


class GameEngine:
    """Manages WorldState, Tianyi Event Bus, Post-Reply Hook, saves, and live court debates."""

    def __init__(
        self,
        data_path: Path = WORLD_DATA_PATH,
        saves_dir: Path = SAVES_DIR,
        llm_client: Optional[AsyncLLMClient] = None,
        tianyi: Optional[TianyiEngine] = None,
    ):
        self.data_path = data_path
        self.saves_dir = saves_dir
        self.saves_dir.mkdir(parents=True, exist_ok=True)
        self.llm = llm_client or AsyncLLMClient()
        self.store = TianyiStore()
        self.tianyi = tianyi or TianyiEngine(store=self.store)
        if self.tianyi.store is None:
            self.tianyi.store = self.store
        self._routine_pool: List[dict] = []
        self._next_memorial_seq = 1
        self._next_entry_seq = 10
        self._subscribers: Set[asyncio.Queue] = set()
        self._tasks: Set[asyncio.Task] = set()
        self.world: WorldState = self._load_initial_world()
        self.store.sync_from_world(self.world)

    def _record_ledger_entry(self, entry: TianyiEntry) -> None:
        self.world.tianyi_ledger.insert(0, entry)
        self.store.add_event(entry)

    def _load_initial_world(self) -> WorldState:
        with self.data_path.open("r", encoding="utf-8") as f:
            raw = json.load(f)

        self._routine_pool = raw.get("routine_pool", [])
        officials: Dict[str, OfficialState] = {}
        for oid, odata in raw.get("officials", {}).items():
            o_copy = dict(odata)
            svg_ids = (
                "fuheng", "aligun", "dingchang", "gaojin", "xu_shu",
                "wu_cheng", "wang_kai", "zhao_you", "fang_guancheng", "you_bashi",
            )
            default_ext = "svg" if oid in svg_ids else "jpg"
            o_copy.setdefault("portrait", f"/static/assets/portraits/{oid}.{default_ext}")
            officials[oid] = OfficialState(**o_copy)

        counties = {
            cid: CountyDossier(**cdata)
            for cid, cdata in raw.get("counties", {}).items()
        }
        empire_compendium = EmpireCompendium(**raw.get("empire_compendium", {}))
        tianyi_provinces = {
            pname: ProvinceTruth(**pdata)
            for pname, pdata in raw.get("tianyi_provinces", {}).items()
        }
        emperor_provinces = {
            pname: ProvinceImpression(**pdata)
            for pname, pdata in raw.get("emperor_provinces", {}).items()
        }
        tianyi_ledger = [TianyiEntry(**e) for e in raw.get("initial_tianyi_ledger", [])]
        memorials = [Memorial(**m) for m in raw.get("initial_memorials", [])]
        self._next_memorial_seq = len(memorials) + 1

        world = WorldState(
            day=1,
            date_label=format_qing_date(1),
            ap=4,
            max_ap=6,
            llm_mode=getattr(self.llm, "mode", "auto"),
            last_llm_source=getattr(self.llm, "last_source", "ready"),
            officials=officials,
            counties=counties,
            empire_compendium=empire_compendium,
            emperor_provinces=emperor_provinces,
            tianyi_provinces=tianyi_provinces,
            tianyi_ledger=tianyi_ledger,
            pending_dispatches=[],
            memorials=memorials,
            ending=None,
            routine_index=0,
            pending_tasks=0,
            court=CourtSessionState(),
        )
        capital_official_ids = {"fuheng", "liutongxun", "aligun"}
        for o in world.officials.values():
            if o.id in capital_official_ids:
                o.in_capital = True
        return world

    def _ensure_capital_flags(self) -> None:
        if not any(o.in_capital for o in self.world.officials.values()):
            for o in self.world.officials.values():
                if o.id in {"fuheng", "liutongxun", "aligun"}:
                    o.in_capital = True

    def _process_summon_arrivals(self) -> List[OfficialState]:
        arrived: List[OfficialState] = []
        for o in self.world.officials.values():
            if not o.in_capital and o.summon_arrive_day is not None and self.world.day >= o.summon_arrive_day:
                o.in_capital = True
                o.summon_arrive_day = None
                summary = f"{o.title}{o.name}奉旨驰抵京师，已在乾清门外候旨陛见。"
                o.memory.append(f"[{self.world.date_label}] {summary}")
                self._record_ledger_entry(
                    TianyiEntry(
                        id=self._new_entry_id(),
                        day=self.world.day,
                        date_label=self.world.date_label,
                        kind="official_action",
                        actor=o.name,
                        location="京师",
                        summary=summary,
                        visible_to=["ALL"],
                        notify_agents=[],
                    )
                )
                arrived.append(o)
                self._broadcast(
                    {
                        "type": "official_arrived",
                        "official_id": o.id,
                        "official_name": o.name,
                        "official_title": o.title,
                    }
                )
        return arrived

    def _enqueue_or_wake(
        self,
        official_ids: List[str],
        trigger_summary: str,
        ledger_entry_id: Optional[str] = None,
        reply_to_id: Optional[str] = None,
        category: str = "危机",
        respect_distance: bool = True,
    ) -> List[str]:
        """Wake in-capital officials immediately; queue out-of-capital officials with post-road courier delay."""
        immediate: List[str] = []
        for oid in official_ids:
            off = self.world.officials.get(oid)
            if not off:
                continue
            if not respect_distance or off.in_capital:
                if oid not in immediate:
                    immediate.append(oid)
                continue
            delay = estimate_roundtrip_days(
                off.province,
                in_capital=off.in_capital,
                urgent=(category in ("危机", "互参")),
                weather_delay=self.store.get_weather_courier_delay(off.province),
            )
            existing = next(
                (d for d in self.world.pending_dispatches if d.target_official_id == oid),
                None,
            )
            if existing:
                if not (ledger_entry_id and existing.ledger_entry_id == ledger_entry_id):
                    existing.summary = f"{existing.summary}\n【续接新旨/新情】{trigger_summary}"
                    if reply_to_id:
                        existing.reply_to_id = reply_to_id
                    if ledger_entry_id:
                        existing.ledger_entry_id = ledger_entry_id
            else:
                self.world.pending_dispatches.append(
                    CourierDispatch(
                        id=self._new_entry_id(),
                        target_official_id=oid,
                        deliver_day=self.world.day + delay,
                        summary=trigger_summary,
                        category=category,  # type: ignore[arg-type]
                        reply_to_id=reply_to_id,
                        ledger_entry_id=ledger_entry_id,
                    )
                )
        self.store.sync_dispatches(self.world)
        return immediate

    def _process_courier_arrivals(self, spawn_background: bool = True) -> List[CourierDispatch]:
        """Deliver due post-road dispatches once world.day reaches deliver_day."""
        due: List[CourierDispatch] = []
        remaining: List[CourierDispatch] = []
        for d in self.world.pending_dispatches:
            if d.deliver_day <= self.world.day:
                due.append(d)
            else:
                remaining.append(d)
        self.world.pending_dispatches = remaining
        self.store.sync_dispatches(self.world)
        if not due:
            return []

        for d in due:
            if d.ledger_entry_id:
                for entry in self.world.tianyi_ledger:
                    if entry.id == d.ledger_entry_id and "ALL" not in entry.visible_to:
                        if d.target_official_id not in entry.visible_to:
                            entry.visible_to.append(d.target_official_id)
                            self.store.add_event(entry)
                        break

        if spawn_background:
            async def _deliver_runner() -> None:
                self.world.pending_tasks += 1
                self._broadcast({"type": "pending_update", "pending_tasks": self.world.pending_tasks})
                try:
                    await asyncio.gather(
                        *[
                            self._run_official_reaction(
                                d.target_official_id,
                                d.summary,
                                reply_to_id=d.reply_to_id,
                                category=d.category,
                            )
                            for d in due[:3]
                        ]
                    )
                except Exception as exc:
                    self._broadcast({"type": "bg_error", "official_id": "courier", "error": str(exc)})
                finally:
                    self.world.pending_tasks = max(0, self.world.pending_tasks - 1)
                    self._broadcast({"type": "pending_update", "pending_tasks": self.world.pending_tasks})

            task = asyncio.create_task(_deliver_runner())
            self._tasks.add(task)
            task.add_done_callback(self._tasks.discard)

        return due

    def get_player_view(self) -> Dict[str, Any]:
        """Return Emperor-visible state ONLY (strictly strips Tianyi Ledger & ground truth)."""
        data = self.world.model_dump()
        data.pop("tianyi_ledger", None)
        data.pop("tianyi_provinces", None)
        data.pop("pending_dispatches", None)
        data["has_autosave"] = (self.saves_dir / "_autosave.json").exists()
        pending_m = sum(1 for m in self.world.memorials if m.status != "rescripted")
        unread_m = sum(1 for m in self.world.memorials if m.status == "unread")
        summon_transit = sum(1 for o in self.world.officials.values() if o.summon_arrive_day is not None)
        data["pending_memorials_count"] = pending_m
        data["unread_memorials_count"] = unread_m
        data["in_transit_count"] = len(self.world.pending_dispatches) + summon_transit
        data["in_transit_dispatches"] = [
            {
                "official_name": self.world.officials[d.target_official_id].name
                if d.target_official_id in self.world.officials
                else d.target_official_id,
                "province": self.world.officials[d.target_official_id].province
                if d.target_official_id in self.world.officials
                else "",
                "distance_li": PROVINCE_POST_LI.get(
                    self.world.officials[d.target_official_id].province, 2400
                )
                if d.target_official_id in self.world.officials
                else 2400,
                "deliver_day": d.deliver_day,
                "days_left": max(1, d.deliver_day - self.world.day),
            }
            for d in self.world.pending_dispatches
        ]
        data["suggest_advance"] = (pending_m == 0) or (unread_m == 0 and self.world.turn_rescripted_count >= 1)
        # Strip un-audited raw_evidence from /api/state JSON until unlocked or concluded
        if not self.world.campaign_concluded:
            for m in data.get("memorials", []):
                if not m.get("raw_evidence_unlocked"):
                    m["raw_evidence"] = ""
                    m["classical_raw_evidence"] = ""
        # Also hide private secrets & private memories of officials from player UI
        for o in data.get("officials", {}).values():
            o["private_secrets"] = []
            o["memory"] = []
            o["travel_days"] = PROVINCE_TRAVEL_DAYS.get(o.get("province", ""), 10)
            o["roundtrip_days"] = estimate_roundtrip_days(
                o.get("province", ""),
                in_capital=bool(o.get("in_capital")),
                urgent=True,
            )
        return data

    def _autosave(self) -> None:
        try:
            self.save_game("_autosave")
        except Exception:
            pass

    def reset(self) -> WorldState:
        for t in list(self._tasks):
            t.cancel()
        self._tasks.clear()
        self.world = self._load_initial_world()
        self.store.sync_from_world(self.world)
        self._broadcast({"type": "state_update", "reason": "reset"})
        return self.world

    def set_llm_mode(self, mode: Literal["auto", "live", "mock"]) -> WorldState:
        if hasattr(self.llm, "mode"):
            self.llm.mode = mode
        self.world.llm_mode = mode
        self._broadcast({"type": "state_update", "reason": "llm_mode"})
        return self.world

    def set_language_style(self, style: Literal["vernacular", "classical"]) -> WorldState:
        self.world.language_style = style
        self._broadcast({"type": "state_update", "reason": "language_style"})
        return self.world

    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=100)
        self._subscribers.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        self._subscribers.discard(q)

    def _broadcast(self, event: Dict[str, Any]) -> None:
        for q in list(self._subscribers):
            try:
                q.put_nowait(event)
            except asyncio.QueueFull:
                pass

    def _new_memorial_id(self) -> str:
        mid = f"M-{self._next_memorial_seq:03d}"
        self._next_memorial_seq += 1
        return mid

    def _new_entry_id(self) -> str:
        self._next_entry_seq += 1
        return f"TY-IN-{self._next_entry_seq:03d}"

    def _get_memorial(self, memorial_id: str) -> Memorial:
        for m in self.world.memorials:
            if m.id == memorial_id:
                return m
        raise KeyError(f"Memorial {memorial_id} not found")

    def _update_emperor_province(self, province: str, status_tag: str, summary: str) -> None:
        """Update Emperor's impression of a province while preserving its gazetteer bio."""
        existing = self.world.emperor_provinces.get(province)
        if not existing:
            return
        self.world.emperor_provinces[province] = ProvinceImpression(
            name=province,
            status_tag=status_tag,
            summary=summary,
            province_bio=existing.province_bio,
        )

    def mark_read(self, memorial_id: str) -> Memorial:
        m = self._get_memorial(memorial_id)
        if m.status == "unread":
            m.status = "read"
        m.is_new = False
        return m

    def audit_memorial(self, memorial_id: str) -> Memorial:
        m = self._get_memorial(memorial_id)
        if m.raw_evidence_unlocked:
            return m
        if self.world.ap < 1:
            raise ValueError("御案密查令已用完，请批阅奏折或暂歇待折补充。")
        self.world.ap -= 1
        self.world.audit_count += 1
        m.raw_evidence_unlocked = True

        # Sync discovered ground truth summary onto Emperor's map impression for that province
        off = self.world.officials.get(m.author_id)
        if off and off.province in self.world.emperor_provinces:
            snippet = (m.raw_evidence or "").replace("\n", " ")[:90]
            self._update_emperor_province(
                off.province,
                "密查有异",
                f"已密查《{m.title}》原案：{snippet}...",
            )
            self._update_county_impression(off.province, off.county, "密查有异", f"已密查《{m.title}》原案：{snippet}...")

        self._record_ledger_entry(
            TianyiEntry(
                id=self._new_entry_id(),
                day=self.world.day,
                date_label=self.world.date_label,
                kind="imperial_order",
                actor="粘杆处",
                location=off.province if off else "京师",
                summary=f"皇上密遣粘杆处调阅{m.author_name}《{m.title}》底层大牢原案，查知隐情。",
                visible_to=[],
                notify_agents=[],
            )
        )
        self._autosave()
        self._broadcast({"type": "state_update", "reason": "audit", "memorial_id": memorial_id})
        return m

    def submit_rescript(
        self,
        memorial_id: str,
        rescript_text: str,
        forward_to_ids: Optional[List[str]] = None,
        spawn_background: bool = True,
    ) -> Memorial:
        m = self._get_memorial(memorial_id)
        forward_ids = [oid for oid in (forward_to_ids or []) if oid in self.world.officials and oid != m.author_id]

        m.rescript = rescript_text.strip()
        m.status = "rescripted"
        m.is_new = False
        self.world.rescript_count += 1
        self.world.turn_rescripted_count += 1
        author_province = self.world.officials[m.author_id].province if m.author_id in self.world.officials else "京师"

        for oid in forward_ids:
            if oid not in m.forwarded_to:
                m.forwarded_to.append(oid)
        if forward_ids:
            self.world.confront_count += 1

        vis = ["ALL"] if m.channel == "明发奏折" else list({m.author_id, *forward_ids})
        entry = TianyiEntry(
            id=self._new_entry_id(),
            day=self.world.day,
            date_label=self.world.date_label,
            kind="imperial_order",
            actor="乾隆皇帝",
            location=author_province,
            summary=f"皇上就{m.author_name}《{m.title}》下达朱批：「{m.rescript}」" + (f"（抄发给 {','.join(forward_ids)} 对质）" if forward_ids else ""),
            visible_to=vis,
            notify_agents=[],
        )
        self._record_ledger_entry(entry)
        self._autosave()
        self._broadcast({"type": "state_update", "reason": "rescript", "memorial_id": memorial_id})

        if spawn_background:
            must_wake = []
            if m.author_id in self.world.officials:
                must_wake.append(m.author_id)
            for fid in forward_ids:
                if fid not in must_wake:
                    must_wake.append(fid)
            self._spawn_tianyi_and_dispatch(
                entry,
                must_wake=must_wake,
                reply_to_id=m.id,
                forward_ids=forward_ids,
                evolve_world=False,
                respect_distance=True,
            )

        return m

    def issue_public_edict(
        self,
        edict_type: Literal["crackdown", "lenient"],
        custom_text: str = "",
        spawn_background: bool = True,
    ) -> str:
        is_v = self.world.language_style == "vernacular"
        if edict_type == "crackdown":
            default_txt = (
                "传朕旨意：各省巡抚立刻全国大搜捕！凡是外地和尚道士、剃头匠和流浪乞丐，一律严加盘查审问，绝不许放跑一个！"
                if is_v
                else "着各省督抚严饬所属大索天下，凡游方僧道、剃头流丐俱严加盘诘，勿使一名漏网！"
            )
        else:
            default_txt = (
                "传朕旨意：各省巡抚必须谨慎断案、安抚百姓！严禁动用酷刑逼供攀咬无辜，谁敢屈打好人当妖党，重治不贷！"
                if is_v
                else "着各省督抚慎刑审断，严禁酷刑逼供攀扯无辜，倘有诬良为妖者重治其罪！"
            )
        text = custom_text.strip() or default_txt

        entry = TianyiEntry(
            id=self._new_entry_id(),
            day=self.world.day,
            date_label=self.world.date_label,
            kind="imperial_order",
            actor="乾隆皇帝",
            location="天下",
            summary=f"明发上谕传遍各省：「{text}」",
            visible_to=["ALL"],
            notify_agents=[],
        )
        self._record_ledger_entry(entry)
        self._autosave()
        self._broadcast({"type": "state_update", "reason": "edict"})

        if spawn_background:
            self._spawn_tianyi_and_dispatch(entry, must_wake=[], respect_distance=True)
        return text

    def _spawn_tianyi_and_dispatch(
        self,
        trigger_entry: TianyiEntry,
        must_wake: Optional[List[str]] = None,
        reply_to_id: Optional[str] = None,
        forward_ids: Optional[List[str]] = None,
        evolve_world: bool = False,
        respect_distance: bool = True,
    ) -> None:
        self.world.pending_tasks += 1
        self._broadcast({"type": "pending_update", "pending_tasks": self.world.pending_tasks})

        async def _runner() -> None:
            try:
                tianyi_notify = await self.tianyi.adjudicate_event(
                    self.world, self.llm, trigger_entry, chain_depth=0
                )
                self.world.last_llm_source = getattr(self.llm, "last_source", "unknown")

                wake_candidates: List[str] = []
                for oid in (must_wake or []) + tianyi_notify:
                    if oid in self.world.officials and oid not in wake_candidates:
                        wake_candidates.append(oid)

                immediate_ids = self._enqueue_or_wake(
                    wake_candidates,
                    trigger_summary=trigger_entry.summary,
                    ledger_entry_id=trigger_entry.id,
                    reply_to_id=reply_to_id,
                    category="互参" if (forward_ids and any(fid in wake_candidates for fid in forward_ids)) else "危机",
                    respect_distance=respect_distance,
                )

                # Concurrently wake in-capital / immediate officials
                if immediate_ids:
                    await asyncio.gather(
                        *[
                            self._run_official_reaction(
                                oid,
                                trigger_entry.summary,
                                reply_to_id=reply_to_id,
                                category="互参" if (forward_ids and oid in forward_ids) else "危机",
                            )
                            for oid in immediate_ids[:3]
                        ]
                    )

                if evolve_world:
                    evolved_notify = await self.tianyi.advance_five_days(self.world, self.llm)
                    if evolved_notify:
                        evo_immediate = self._enqueue_or_wake(
                            evolved_notify,
                            trigger_summary=f"时维{self.world.date_label}，近日地方天时与民间风声有变，请据实具奏最新情形。",
                            category="危机",
                            respect_distance=True,
                        )
                        if evo_immediate:
                            await asyncio.gather(
                                *[
                                    self._run_official_reaction(
                                        oid,
                                        f"时维{self.world.date_label}，近日地方天时与民间风声有变，请据实具奏最新情形。",
                                        category="危机",
                                    )
                                    for oid in evo_immediate[:2]
                                ]
                            )
                    self._autosave()
                    self._broadcast({"type": "state_update", "reason": "auto_cycle"})
            except Exception as exc:
                self._broadcast({"type": "bg_error", "official_id": "tianyi", "error": str(exc)})
            finally:
                self.world.pending_tasks = max(0, self.world.pending_tasks - 1)
                self._broadcast({"type": "pending_update", "pending_tasks": self.world.pending_tasks})

        task = asyncio.create_task(_runner())
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _run_official_reaction(
        self,
        official_id: str,
        trigger_text: str,
        reply_to_id: Optional[str] = None,
        category: str = "危机",
    ) -> None:
        ctx = ContextAssembler.build_official_context(self.world, official_id, trigger_text)
        raw_resp = await self.llm.complete(ctx["system_prompt"], ctx["user_prompt"], temperature=0.8)
        self.world.last_llm_source = getattr(self.llm, "last_source", "unknown")

        memorial, secret_action = self._ingest_official_output(
            official_id=official_id,
            raw_output=raw_resp,
            reply_to_id=reply_to_id,
            default_category=category,
        )
        self._broadcast({"type": "new_memorial", "memorial": memorial.model_dump()})

        # Post-Reply Hook: asynchronously feed official's real ground action back into Tianyi without blocking
        if secret_action and secret_action not in ("无", "暂无", "none", "None"):
            off = self.world.officials[official_id]
            action_entry = TianyiEntry(
                id=self._new_entry_id(),
                day=self.world.day,
                date_label=self.world.date_label,
                kind="official_action",
                actor=off.name,
                location=off.province,
                summary=f"{off.name}背地里采取了实际行动：{secret_action}",
                visible_to=[official_id],
                notify_agents=[],
            )
            self._record_ledger_entry(action_entry)
            t_hook = asyncio.create_task(
                self.tianyi.adjudicate_event(self.world, self.llm, action_entry, chain_depth=1)
            )
            self._tasks.add(t_hook)
            t_hook.add_done_callback(self._tasks.discard)

    def _ingest_official_output(
        self,
        official_id: str,
        raw_output: str,
        reply_to_id: Optional[str] = None,
        default_category: str = "危机",
    ) -> tuple[Memorial, str]:
        official = self.world.officials[official_id]

        ch_raw = _extract_tag(raw_output, "CHANNEL")
        channel = "明发奏折" if "明" in ch_raw else "密折"
        title = _extract_tag(raw_output, "TITLE") or f"{official.name}再奏地方情形折"
        classical_title = _extract_tag(raw_output, "CLASSICAL_TITLE") or title
        impression_tag = _extract_tag(raw_output, "IMPRESSION_TAG") or ("严查缉拿" if "严" in title else "续报情形")
        content = _extract_tag(raw_output, "CONTENT")
        if not content and "<CONTENT>" in raw_output:
            after_start = raw_output.split("<CONTENT>", 1)[1]
            content = re.split(r"</?(?:CLASSICAL_CONTENT|RAW_EVIDENCE|CLASSICAL_RAW_EVIDENCE|SECRET_ACTION|MEMORY_NOTE|IMPRESSION_TAG|CHANNEL|TITLE|CLASSICAL_TITLE)>", after_start, maxsplit=1)[0].strip()
        if not content:
            stripped = re.sub(r"<[A-Z_]+>.*?</[A-Z_]+>", "", raw_output, flags=re.DOTALL).strip()
            content = re.sub(r"</?[A-Z_]+>", "", stripped).strip() or "（该折墨迹模糊，驿马送达时字句略有残缺。）"
        classical_content = _extract_tag(raw_output, "CLASSICAL_CONTENT") or content
        raw_evidence = _extract_tag(raw_output, "RAW_EVIDENCE") or "（地方大牢与保甲原始记录尚待进一步密查核实。）"
        classical_raw_evidence = _extract_tag(raw_output, "CLASSICAL_RAW_EVIDENCE") or raw_evidence
        secret_action = _extract_tag(raw_output, "SECRET_ACTION")
        mem_note = _extract_tag(raw_output, "MEMORY_NOTE")

        if mem_note:
            official.memory.append(f"[{self.world.date_label}] {mem_note}")
        else:
            official.memory.append(f"[{self.world.date_label}] 呈递{channel}《{title}》")

        # Update Emperor's impression of that province & county based ONLY on what was reported
        if official.province in self.world.emperor_provinces:
            self._update_emperor_province(
                official.province,
                impression_tag[:8],
                f"{official.name}（{channel}）奏称：《{title}》。",
            )
        self._update_county_impression(
            official.province,
            official.county,
            impression_tag[:8],
            f"{official.name}奏称：《{title}》。",
        )

        memorial = Memorial(
            id=self._new_memorial_id(),
            day=self.world.day,
            date_label=self.world.date_label,
            author_id=official.id,
            author_name=official.name,
            author_title=official.title,
            channel=channel,  # type: ignore[arg-type]
            category=default_category,  # type: ignore[arg-type]
            title=title[:32],
            content=content,
            raw_evidence=raw_evidence,
            classical_title=classical_title[:32],
            classical_content=classical_content,
            classical_raw_evidence=classical_raw_evidence,
            raw_evidence_unlocked=False,
            forwarded_to=[],
            rescript=None,
            status="unread",
            is_new=True,
            reply_to_id=reply_to_id,
        )
        self.world.memorials.insert(0, memorial)
        self._autosave()
        return memorial, secret_action

    def _update_county_impression(self, province: str, county_name: str, tag: str, summary: str) -> None:
        if not county_name:
            return
        for c in self.world.counties.values():
            if c.province == province and (c.name == county_name or c.prefecture == county_name):
                c.known_tag = tag
                c.known_summary = summary

    def _inject_next_routine_memorial(self) -> Optional[Memorial]:
        if not self._routine_pool:
            return None
        item = self._routine_pool[self.world.routine_index % len(self._routine_pool)]
        self.world.routine_index += 1
        author_id = item.get("author_id") or f"routine_{self.world.routine_index}"
        routine_m = Memorial(
            id=self._new_memorial_id(),
            day=self.world.day,
            date_label=self.world.date_label,
            author_id=author_id,
            author_name=item["author_name"],
            author_title=item["author_title"],
            channel=item["channel"],
            category="常政",
            title=item["title"],
            content=item["content"],
            raw_evidence=item.get("impact_hint"),
            classical_title=item.get("classical_title"),
            classical_content=item.get("classical_content"),
            classical_raw_evidence=item.get("impact_hint"),
            raw_evidence_unlocked=False,
            status="unread",
            is_new=True,
        )
        self.world.memorials.insert(0, routine_m)
        prov = item.get("province")
        if prov and prov in self.world.emperor_provinces:
            self._update_emperor_province(
                prov,
                "常政急递",
                f"{item['author_name']}呈报《{item['title']}》。",
            )
        if prov and item.get("county"):
            self._update_county_impression(
                prov,
                item["county"],
                "常政急递",
                f"{item['author_name']}呈报《{item['title']}》。",
            )
        return routine_m

    def advance_turn(self, spawn_background: bool = True) -> WorldState:
        """Advance 5 days, replenish AP, inject routine memorial, and let Tianyi evolve weather & world."""
        self.world.day += 5
        self.world.date_label = format_qing_date(self.world.day)
        self.world.turn_rescripted_count = 0
        self._process_summon_arrivals()
        self._process_courier_arrivals(spawn_background=spawn_background)
        self.world.ap = min(self.world.max_ap, self.world.ap + 3)
        self._inject_next_routine_memorial()

        self._autosave()
        self._broadcast({"type": "state_update", "reason": "advance"})

        if spawn_background:
            self.world.pending_tasks += 1
            self._broadcast({"type": "pending_update", "pending_tasks": self.world.pending_tasks})

            async def _advance_runner() -> None:
                try:
                    wake = await self.tianyi.advance_five_days(self.world, self.llm)
                    self.world.last_llm_source = getattr(self.llm, "last_source", "unknown")
                    immediate = self._enqueue_or_wake(
                        wake,
                        trigger_summary=f"时维{self.world.date_label}，近日地方天时与民间风声有变，请据实（或按你盘算）具奏最新情形。",
                        category="危机",
                        respect_distance=True,
                    )
                    if immediate:
                        await asyncio.gather(
                            *[
                                self._run_official_reaction(
                                    oid,
                                    f"时维{self.world.date_label}，近日地方天时与民间风声有变，请据实（或按你盘算）具奏最新情形。",
                                    category="危机",
                                )
                                for oid in immediate[:2]
                            ]
                        )
                except Exception as exc:
                    self._broadcast({"type": "bg_error", "official_id": "tianyi", "error": str(exc)})
                finally:
                    self.world.pending_tasks = max(0, self.world.pending_tasks - 1)
                    self._broadcast({"type": "pending_update", "pending_tasks": self.world.pending_tasks})

            task = asyncio.create_task(_advance_runner())
            self._tasks.add(task)
            task.add_done_callback(self._tasks.discard)

        return self.world

    async def conclude_campaign(self) -> Dict[str, Any]:
        ending = await self.tianyi.conclude_verdict(self.world, self.llm)
        self.world.campaign_concluded = True
        self.world.last_llm_source = getattr(self.llm, "last_source", "unknown")
        self._autosave()
        self._broadcast({"type": "ending", "ending": ending})
        return ending

    # ---- Save / Load Persistence ----

    def save_game(self, slot_name: str = "") -> Dict[str, Any]:
        clean = re.sub(r"[^\w\u4e00-\u9fff-]", "_", slot_name.strip()) or datetime.now().strftime("御案_%Y%m%d_%H%M%S")
        path = self.saves_dir / f"{clean}.json"
        payload = {
            "slot": clean,
            "saved_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "next_memorial_seq": self._next_memorial_seq,
            "world": self.world.model_dump(),
        }
        with path.open("w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        return {"slot": clean, "saved_at": payload["saved_at"]}

    def list_saves(self) -> List[Dict[str, Any]]:
        items = []
        for path in sorted(self.saves_dir.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True):
            if path.stem == "_autosave":
                continue
            try:
                with path.open("r", encoding="utf-8") as f:
                    data = json.load(f)
                w = data.get("world", {})
                items.append({
                    "slot": data.get("slot", path.stem),
                    "saved_at": data.get("saved_at", ""),
                    "date_label": w.get("date_label", ""),
                })
            except Exception:
                continue
        return items

    def load_game(self, slot_name: str) -> WorldState:
        path = self.saves_dir / f"{slot_name}.json"
        if not path.exists():
            raise FileNotFoundError(f"存档 {slot_name} 不存在")
        for t in list(self._tasks):
            t.cancel()
        self._tasks.clear()

        with path.open("r", encoding="utf-8") as f:
            data = json.load(f)
        self._next_memorial_seq = int(data.get("next_memorial_seq", 10))
        self.world = WorldState(**data["world"])
        self._ensure_capital_flags()
        self.store.sync_from_world(self.world)
        self.world.pending_tasks = 0
        self._broadcast({"type": "state_update", "reason": "load"})
        return self.world

    # ---- Live Court Debate ----

    def summon_to_capital(self, official_id: str, spawn_background: bool = True) -> OfficialState:
        if official_id not in self.world.officials:
            raise KeyError(f"Official {official_id} not found")
        off = self.world.officials[official_id]
        if off.in_capital:
            return off
        if off.summon_arrive_day is not None:
            rem = max(1, off.summon_arrive_day - self.world.day)
            raise ValueError(f"{off.name}已在赴京途中，尚余约 {rem} 日抵京。")

        days = PROVINCE_TRAVEL_DAYS.get(off.province, 10)
        off.summon_arrive_day = self.world.day + days
        summary = f"传旨召{off.title}{off.name}自{off.province}星夜进京陛见（驿程约 {days} 日）。"
        entry = TianyiEntry(
            id=self._new_entry_id(),
            day=self.world.day,
            date_label=self.world.date_label,
            kind="imperial_order",
            actor="乾隆皇帝",
            location=off.province,
            summary=summary,
            visible_to=["ALL"],
            notify_agents=[],
        )
        self._record_ledger_entry(entry)
        self._autosave()
        self._broadcast({"type": "state_update", "reason": "summon"})
        if spawn_background:
            self._spawn_tianyi_and_dispatch(entry, must_wake=[], respect_distance=True)
        return off

    def return_to_post(self, official_id: str) -> OfficialState:
        if official_id not in self.world.officials:
            raise KeyError(f"Official {official_id} not found")
        off = self.world.officials[official_id]
        if off.province == "直隶":
            raise ValueError(f"{off.name}本系在京大臣，无须离京回任。")
        if not off.in_capital:
            return off
        off.in_capital = False
        off.summon_arrive_day = None
        if off.id in self.world.court.participants:
            self.world.court.participants = [pid for pid in self.world.court.participants if pid != off.id]
        self._record_ledger_entry(
            TianyiEntry(
                id=self._new_entry_id(),
                day=self.world.day,
                date_label=self.world.date_label,
                kind="imperial_order",
                actor="乾隆皇帝",
                location="京师",
                summary=f"皇上谕令{off.title}{off.name}陛辞出京，返归{off.province}本任。",
                visible_to=["ALL"],
                notify_agents=[],
            )
        )
        self._autosave()
        self._broadcast({"type": "state_update", "reason": "return_to_post"})
        return off

    def start_court(
        self,
        participant_ids: List[str],
        topic: str,
        disclosed_memorial_ids: Optional[List[str]] = None,
    ) -> CourtSessionState:
        valid_ids: List[str] = []
        for oid in participant_ids:
            if oid not in self.world.officials:
                continue
            off = self.world.officials[oid]
            if not off.in_capital:
                raise ValueError(f"{off.name}远在{off.province}，尚未抵京，须先传旨进京方能上殿对质。")
            if oid not in valid_ids:
                valid_ids.append(oid)

        if len(valid_ids) < 1:
            valid_ids = [o.id for o in self.world.officials.values() if o.in_capital]

        self.world.court = CourtSessionState(
            active=True,
            topic=topic.strip() or "讨论江南割辫叫魂案怎么查",
            participants=valid_ids,
            disclosed_memorial_ids=disclosed_memorial_ids or [],
            transcript=[],
            streaming_speaker_id=None,
        )
        return self.world.court

    def _extract_court_mentions(
        self,
        text: str,
        participants: List[str],
        exclude_id: Optional[str] = None,
    ) -> List[str]:
        found: List[str] = []
        for oid in participants:
            if oid == exclude_id or oid not in self.world.officials:
                continue
            name = self.world.officials[oid].name
            if f"@{name}" in text and oid not in found:
                found.append(oid)
        return found

    def add_emperor_interjection(
        self,
        content: str,
        disclose_memorial_id: Optional[str] = None,
        quoted_speaker: Optional[str] = None,
        quoted_excerpt: Optional[str] = None,
    ) -> CourtSessionState:
        if not self.world.court.active:
            raise ValueError("尚未开启朝堂召对")
        if disclose_memorial_id and disclose_memorial_id not in self.world.court.disclosed_memorial_ids:
            self.world.court.disclosed_memorial_ids.append(disclose_memorial_id)

        clean_content = content.strip()
        mentions = self._extract_court_mentions(clean_content, self.world.court.participants)
        self.world.court.transcript.append(
            CourtTurn(
                speaker_id="emperor",
                speaker_name="乾隆皇帝",
                speaker_title="御前天语",
                avatar_char="朕",
                faction="天子",
                role="emperor",
                content=clean_content,
                quoted_speaker=quoted_speaker,
                quoted_excerpt=quoted_excerpt,
                mentions=mentions,
            )
        )
        return self.world.court

    def close_court(self, spawn_background: bool = True) -> Optional[TianyiEntry]:
        """Archive the court session into Tianyi Ledger (visible ONLY to present participants) and adjudicate."""
        court = self.world.court
        if not court.active:
            return None
        court.active = False
        if not court.transcript:
            self._autosave()
            self._broadcast({"type": "state_update", "reason": "court_close"})
            return None

        snippets = []
        for t in court.transcript[-8:]:
            who = "皇上" if t.role == "emperor" else t.speaker_name
            snippets.append(f"{who}：「{t.content[:70]}」")
        summary = f"乾清宫朝堂召对（议题：{court.topic}）：" + "；".join(snippets)

        for oid in court.participants:
            off = self.world.officials.get(oid)
            if off:
                off.memory.append(f"[{self.world.date_label}] 乾清宫召对（{court.topic}）后退朝。")

        entry = TianyiEntry(
            id=self._new_entry_id(),
            day=self.world.day,
            date_label=self.world.date_label,
            kind="imperial_order",
            actor="乾清宫朝堂",
            location="京师",
            summary=summary,
            visible_to=list(court.participants),
            notify_agents=[],
        )
        self._record_ledger_entry(entry)
        self._autosave()
        self._broadcast({"type": "state_update", "reason": "court_close"})

        if spawn_background:
            self._spawn_tianyi_and_dispatch(entry, must_wake=[], respect_distance=True)
        return entry

    def court_decree(
        self,
        target_id: str,
        action: Literal["reprimand", "dismiss", "praise"],
        spawn_background: bool = True,
    ) -> CourtSessionState:
        if not self.world.court.active:
            raise ValueError("尚未开启朝堂召对")
        if target_id not in self.world.officials:
            raise KeyError(f"Official {target_id} not found")

        off = self.world.officials[target_id]
        is_v = self.world.language_style == "vernacular"
        if action == "dismiss":
            off.career_status = "革职拿问"
            speech = (
                f"传朕旨意：{off.name}欺上瞒下、互相推诿，立刻革职拿问，交军机处严审！"
                if is_v
                else f"传朕旨意：{off.name}欺隐推诿、贻误地方，着即革职拿问，交军机处严议！"
            )
        elif action == "reprimand":
            off.career_status = "戴罪立功"
            speech = (
                f"朕严厉申饬{off.name}！限你十天之内彻底查清，要是再敢推诿搪塞，两罪并罚！"
                if is_v
                else f"着严辞申饬{off.name}！限期十日彻底清查，倘再饰辞推诿，二罪并罚！"
            )
        else:
            speech = (
                f"{off.name}说得很有道理，传旨嘉奖，就照你说的仔细核查办理！"
                if is_v
                else f"{off.name}所言切中肯綮，着传旨嘉奖，照所议细心核办！"
            )

        self.world.court.transcript.append(
            CourtTurn(
                speaker_id="emperor",
                speaker_name="乾隆皇帝",
                speaker_title="御前裁断",
                avatar_char="朕",
                faction="天子",
                role="emperor",
                content=speech,
            )
        )
        entry = TianyiEntry(
            id=self._new_entry_id(),
            day=self.world.day,
            date_label=self.world.date_label,
            kind="imperial_order",
            actor="乾隆皇帝",
            location="京师",
            summary=f"乾清宫当庭裁断：{speech}",
            visible_to=["ALL"],
            notify_agents=[],
        )
        self._record_ledger_entry(entry)
        self._autosave()
        self._broadcast({"type": "state_update", "reason": "court_decree"})
        if spawn_background:
            self._spawn_tianyi_and_dispatch(entry, must_wake=[], respect_distance=True)
        return self.world.court

    # ---- Emperor-Visible Dossiers (Information Firewall Enforced) ----

    _PUBLIC_COURT_TIES: Dict[tuple, str] = {
        ("fuheng", "liutongxun"): "同值军机处 · 共参机务",
        ("fuheng", "aligun"): "满洲勋贵 · 共筹滇缅军务",
        ("gaojin", "you_bashi"): "两江督署与两淮盐政公事相涉",
        ("dingchang", "aligun"): "湖广协济滇省兵马粮饷",
        ("yongde", "zhangbao"): "江浙邻省巡抚 · 水陆接壤",
        ("zhangbao", "funihan"): "苏鲁运河邻省巡抚 · 驿递相通",
    }

    def _build_public_official_ties(self, off: OfficialState) -> List[Dict[str, str]]:
        """Build strictly objective bureaucratic/public ties visible to the Emperor."""
        ties: Dict[str, str] = {}
        if off.superior_id and off.superior_id in self.world.officials:
            ties[off.superior_id] = "直属上宪"
        for oid, other in self.world.officials.items():
            if oid == off.id:
                continue
            if other.superior_id == off.id:
                ties[oid] = "直属下属"
            elif other.province == off.province and oid not in ties:
                ties[oid] = f"同驻{off.province}同僚"
            pair = (off.id, oid)
            rev_pair = (oid, off.id)
            if pair in self._PUBLIC_COURT_TIES:
                ties[oid] = self._PUBLIC_COURT_TIES[pair]
            elif rev_pair in self._PUBLIC_COURT_TIES:
                ties[oid] = self._PUBLIC_COURT_TIES[rev_pair]
        return [
            {
                "id": tid,
                "name": self.world.officials[tid].name,
                "title": self.world.officials[tid].title,
                "note": note,
            }
            for tid, note in ties.items()
            if tid in self.world.officials
        ]

    def get_official_dossier(self, official_id: str) -> Dict[str, Any]:
        """Return Emperor-visible resume, objective ties, public events, and memorials for one official."""
        if official_id not in self.world.officials:
            raise KeyError(f"Official {official_id} not found")
        off = self.world.officials[official_id]
        sup = self.world.officials.get(off.superior_id) if off.superior_id else None
        rel_list = self._build_public_official_ties(off)
        profile = {
            "id": off.id,
            "name": off.name,
            "title": off.title,
            "province": off.province,
            "county": off.county,
            "faction": off.faction,
            "self_address": off.self_address,
            "superior_id": off.superior_id,
            "superior_name": f"{sup.name} · {sup.title}" if sup else "直达天听",
            "career_status": off.career_status,
            "in_capital": off.in_capital,
            "summon_arrive_day": off.summon_arrive_day,
            "travel_days": PROVINCE_TRAVEL_DAYS.get(off.province, 10),
            "portrait": off.portrait,
            "historical_bio": off.emperor_dossier_bio or f"{off.name}，现任{off.title}，驻节{off.province}。",
            "relationships": rel_list,
        }
        known_events = [
            {
                "id": e.id,
                "date_label": e.date_label,
                "location": e.location,
                "actor": e.actor,
                "summary": e.summary,
            }
            for e in reversed(self.world.tianyi_ledger)
            if "ALL" in e.visible_to
            and (off.name in e.summary or off.name in e.actor or e.location in (off.province, off.county))
        ][-12:]

        memorials = [
            {
                "id": m.id,
                "title": m.title,
                "classical_title": m.classical_title or m.title,
                "date_label": m.date_label,
                "channel": m.channel,
                "status": m.status,
                "rescript": m.rescript,
            }
            for m in self.world.memorials
            if m.author_id == official_id or official_id in m.forwarded_to
        ]
        return {"official": profile, "known_events": known_events, "memorials": memorials}

    def get_location_dossier(self, province: str, county_id: Optional[str] = None) -> Dict[str, Any]:
        """Return Emperor-visible province + county gazetteers, stationed officials, and public events."""
        impression = self.world.emperor_provinces.get(province)
        prov_counties = [c.model_dump() for c in self.world.counties.values() if c.province == province]
        selected_county = self.world.counties.get(county_id).model_dump() if (county_id and county_id in self.world.counties and self.world.counties[county_id].province == province) else None

        target_officials = []
        for o in self.world.officials.values():
            if o.province != province:
                continue
            if selected_county and o.id not in selected_county["official_ids"] and o.county != selected_county["name"]:
                continue
            target_officials.append(
                {
                    "id": o.id,
                    "name": o.name,
                    "title": o.title,
                    "county": o.county,
                    "portrait": o.portrait,
                    "career_status": o.career_status,
                    "in_capital": o.in_capital,
                }
            )

        loc_names = {province}
        if selected_county:
            loc_names = {selected_county["name"], selected_county["prefecture"]}

        known_events = [
            {
                "id": e.id,
                "date_label": e.date_label,
                "location": e.location,
                "actor": e.actor,
                "summary": e.summary,
            }
            for e in reversed(self.world.tianyi_ledger)
            if "ALL" in e.visible_to
            and (e.location in loc_names or any(loc in e.summary for loc in loc_names))
        ][-12:]

        prov_official_ids = {o.id for o in self.world.officials.values() if o.province == province}
        memorials = [
            {
                "id": m.id,
                "author_id": m.author_id,
                "author_name": m.author_name,
                "title": m.title,
                "classical_title": m.classical_title or m.title,
                "date_label": m.date_label,
                "channel": m.channel,
                "status": m.status,
            }
            for m in self.world.memorials
            if m.author_id in prov_official_ids or province in m.title or (selected_county and selected_county["name"][:2] in m.title)
        ]

        return {
            "province": province,
            "impression": impression.model_dump() if impression else None,
            "selected_county": selected_county,
            "counties": prov_counties,
            "officials": target_officials,
            "known_events": known_events,
            "memorials": memorials,
        }

    def get_empire_dossier(self) -> Dict[str, Any]:
        """Return 1768 Empire Compendium, Qianlong's biography, and current treasury/province overview."""
        return {
            "date_label": self.world.date_label,
            "day": self.world.day,
            "treasury_silver_wan": self.world.treasury_silver_wan,
            "compendium": self.world.empire_compendium.model_dump(),
            "provinces": [p.model_dump() for p in self.world.emperor_provinces.values()],
        }

    def get_tianyi_reveal(self) -> Dict[str, Any]:
        """Reveal full Tianyi ledger, ground truth, and official secrets ONLY after campaign conclusion."""
        if not self.world.campaign_concluded:
            raise PermissionError("大案尚未定谳，天意不可窥测")

        use_classical = self.world.language_style == "classical"
        ledger_items = []
        public_events = 0
        hidden_events = 0
        secret_actions_count = 0
        for e in self.world.tianyi_ledger:
            is_public = "ALL" in e.visible_to
            if is_public:
                public_events += 1
            else:
                hidden_events += 1
            if e.kind == "official_action":
                secret_actions_count += 1
            vis_names = (
                ["朝野公开"]
                if is_public
                else [self.world.officials[oid].name if oid in self.world.officials else oid for oid in e.visible_to]
            )
            ledger_items.append({
                "id": e.id,
                "kind": e.kind,
                "day": e.day,
                "date_label": e.date_label,
                "location": e.location,
                "actor": e.actor,
                "summary": e.summary,
                "is_public": is_public,
                "visible_to_names": vis_names,
                "feasibility": e.feasibility,
            })

        deception_comparisons = []
        for m in self.world.memorials:
            raw_ev = (m.classical_raw_evidence or m.raw_evidence or "") if use_classical else (m.raw_evidence or "")
            if not raw_ev.strip():
                continue
            title = (m.classical_title or m.title) if use_classical else m.title
            content = (m.classical_content or m.content) if use_classical else m.content
            deception_comparisons.append({
                "id": m.id,
                "day": m.day,
                "date_label": m.date_label,
                "official_id": m.author_id,
                "official_name": m.author_name,
                "official_title": m.author_title,
                "channel": m.channel,
                "title": title,
                "content_excerpt": content,
                "raw_evidence": raw_ev,
                "audited": m.raw_evidence_unlocked,
                "rescript": m.rescript or "",
            })

        provinces_truth = []
        for pname, p in self.world.tianyi_provinces.items():
            pdata = p.model_dump()
            emp = self.world.emperor_provinces.get(pname)
            pdata["perceived_status"] = emp.status_tag if emp else ""
            pdata["perceived_summary"] = emp.summary if emp else ""
            provinces_truth.append(pdata)

        officials_truth = []
        for off in self.world.officials.values():
            rels = [
                {
                    "id": tid,
                    "name": self.world.officials[tid].name if tid in self.world.officials else tid,
                    "note": note,
                }
                for tid, note in off.relationships.items()
            ]
            officials_truth.append({
                "id": off.id,
                "name": off.name,
                "title": off.title,
                "career_status": off.career_status,
                "historical_bio": off.historical_bio,
                "private_secrets": off.private_secrets,
                "memory": list(off.memory),
                "relationships": rels,
            })

        return {
            "date_label": self.world.date_label,
            "day": self.world.day,
            "treasury_silver_wan": self.world.treasury_silver_wan,
            "ending": self.world.ending,
            "summary_metrics": {
                "days": self.world.day,
                "memorials_total": len(self.world.memorials),
                "auditable_memorials": len(deception_comparisons),
                "audited_count": self.world.audit_count,
                "public_events": public_events,
                "hidden_events": hidden_events,
                "secret_actions_count": secret_actions_count,
            },
            "deception_comparisons": deception_comparisons,
            "provinces": provinces_truth,
            "ledger": ledger_items,
            "officials": officials_truth,
        }

    async def stream_court_turns(self, count: int = 2) -> AsyncGenerator[str, None]:
        court = self.world.court
        if not court.active or not court.participants:
            yield f"data: {json.dumps({'type': 'error', 'message': '朝堂尚未开启'}, ensure_ascii=False)}\n\n"
            return

        # Disciplined @-driven speaker routing:
        # 1. If Emperor just spoke with @mentions -> ONLY those mentioned officials respond.
        # 2. If Emperor just spoke without @mentions -> present officials respond in order.
        # 3. If audience just opened (empty transcript) -> present officials give opening reports in order.
        queue: List[str] = []
        if court.transcript:
            last_turn = court.transcript[-1]
            if last_turn.role == "emperor":
                if last_turn.mentions:
                    queue = [oid for oid in last_turn.mentions if oid in court.participants]
                else:
                    queue = list(court.participants)
            else:
                if last_turn.mentions:
                    queue = [oid for oid in last_turn.mentions if oid in court.participants and oid != last_turn.speaker_id]
                if not queue:
                    last_idx = court.participants.index(last_turn.speaker_id) if last_turn.speaker_id in court.participants else -1
                    queue = [court.participants[(last_idx + 1) % len(court.participants)]]
        else:
            queue = list(court.participants[:max(1, count)])

        max_turns = max(len(queue), count) + 1
        spoken_this_round: Set[str] = set()
        turns_emitted = 0

        while queue and turns_emitted < max_turns:
            speaker_id = queue.pop(0)
            if speaker_id not in self.world.officials:
                continue
            official = self.world.officials[speaker_id]
            court.streaming_speaker_id = speaker_id
            turns_emitted += 1
            spoken_this_round.add(speaker_id)

            yield f"data: {json.dumps({'type': 'turn_start', 'speaker_id': speaker_id, 'speaker_name': official.name, 'speaker_title': official.title, 'avatar_char': official.avatar_char, 'faction': official.faction}, ensure_ascii=False)}\n\n"

            ctx = ContextAssembler.build_court_context(
                world=self.world,
                speaker_id=speaker_id,
                participants=court.participants,
                transcript=court.transcript,
                disclosed_memorial_ids=court.disclosed_memorial_ids,
                topic=court.topic,
            )

            full_text = ""
            try:
                async for delta in self.llm.stream(ctx["system_prompt"], ctx["user_prompt"], temperature=0.72):
                    full_text += delta
                    yield f"data: {json.dumps({'type': 'token', 'speaker_id': speaker_id, 'delta': delta}, ensure_ascii=False)}\n\n"
                self.world.last_llm_source = getattr(self.llm, "last_source", "unknown")
            except Exception as exc:
                fallback = f"（{official.name}俯首奏对受阻：{exc}）"
                full_text = full_text or fallback
                yield f"data: {json.dumps({'type': 'token', 'speaker_id': speaker_id, 'delta': fallback}, ensure_ascii=False)}\n\n"

            clean_text = full_text.strip()
            reply_mentions = self._extract_court_mentions(clean_text, court.participants, exclude_id=speaker_id)
            court.transcript.append(
                CourtTurn(
                    speaker_id=speaker_id,
                    speaker_name=official.name,
                    speaker_title=official.title,
                    avatar_char=official.avatar_char,
                    faction=official.faction,
                    role="official",
                    content=clean_text,
                    mentions=reply_mentions,
                )
            )
            court.streaming_speaker_id = None
            yield f"data: {json.dumps({'type': 'turn_end', 'speaker_id': speaker_id, 'content': clean_text, 'mentions': reply_mentions}, ensure_ascii=False)}\n\n"

            # Allow at most 1 respectful colleague follow-up if an unvisited official was @-mentioned
            for target_id in reply_mentions:
                if target_id not in spoken_this_round and target_id not in queue and turns_emitted + len(queue) < max_turns:
                    queue.append(target_id)

        yield f"data: {json.dumps({'type': 'debate_idle'}, ensure_ascii=False)}\n\n"
