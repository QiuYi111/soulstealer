"""Tianyi (天意) World Engine: Creator/Arbiter over the unified Tianyi Ledger Event Bus."""

from __future__ import annotations

from dataclasses import dataclass, field
import json
import re
from typing import Any, Dict, List, Optional

from internal.engine.history_archive import HistoryArchive
from internal.engine.models import (
    ScheduledWorldEvent,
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


@dataclass
class TianyiAdjudicationResult:
    """Structured outcome from Tianyi's event-stream and time adjudication."""

    notify_agents: List[str] = field(default_factory=list)
    scheduled_dispatches: List[Dict[str, Any]] = field(default_factory=list)
    scheduled_events: List[Dict[str, Any]] = field(default_factory=list)
    advance_days: int = 0
    advance_reason: str = ""


class TianyiEngine:
    """The world arbiter LLM backed by 1768 historical archives and the Tianyi Ledger."""

    def __init__(self, archive: HistoryArchive | None = None, store: Optional[TianyiStore] = None):
        self.archive = archive or HistoryArchive()
        self.store = store
        self._seq = 10

    def _next_id(self) -> str:
        self._seq += 1
        return f"TY-{self._seq:03d}"

    @staticmethod
    def apply_attribute_update(
        world: WorldState,
        target_type: str,
        target_id: str,
        key: str,
        value: Optional[str],
    ) -> Optional[str]:
        """Set or clear a freeform attribute on province, county, official, or empire. Returns target label if applied."""
        clean_key = str(key or "").strip()
        if not clean_key:
            return None
        ttype = str(target_type or "").strip().lower()
        tid = str(target_id or "").strip()

        target_dict: Optional[Dict[str, str]] = None
        target_label = ""
        if ttype == "province" and tid in world.tianyi_provinces:
            target_dict = world.tianyi_provinces[tid].attributes
            target_label = tid
        elif ttype == "county":
            if tid in world.counties:
                target_dict = world.counties[tid].attributes
                target_label = world.counties[tid].name
            else:
                for c in world.counties.values():
                    if c.name == tid:
                        target_dict = c.attributes
                        target_label = c.name
                        break
        elif ttype == "official":
            if tid in world.officials:
                target_dict = world.officials[tid].attributes
                target_label = world.officials[tid].name
            else:
                for o in world.officials.values():
                    if o.name == tid:
                        target_dict = o.attributes
                        target_label = o.name
                        break
        elif ttype == "empire":
            target_dict = world.attributes
            target_label = "大清朝廷"

        if target_dict is None:
            return None
        if value is None or str(value).strip() == "":
            target_dict.pop(clean_key, None)
        else:
            target_dict[clean_key] = str(value).strip()
        return target_label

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
                + (f" | 属性：{json.dumps(p.attributes, ensure_ascii=False)}" if p.attributes else "")
            )
            for p in world.tianyi_provinces.values()
        ]
        county_attr_lines = [
            f"- {c.name}({c.id}, {c.province})：{json.dumps(c.attributes, ensure_ascii=False)}"
            for c in world.counties.values()
            if c.attributes
        ]
        off_lines = [
            f"- {o.id} ({o.name}, {o.title}, 驻地:{o.province}, {'在京' if o.in_capital else '在外'}, 状态:{o.career_status})"
            + (f" [属性:{json.dumps(o.attributes, ensure_ascii=False)}]" if o.attributes else "")
            for o in world.officials.values()
        ]
        recent_ledger = [
            f"- [{e.id}][{e.date_label}][{e.location}][{e.feasibility}] {e.actor}：{e.summary} (可见:{','.join(e.visible_to)})"
            for e in reversed(world.tianyi_ledger[:14])
        ]
        indexed_block = ""
        if self.store and query_hint:
            hits = self.store.search_events(query_hint, location=location_hint, limit=5)
            hit_lines = [
                f"- [{h['id']}][{h['date_label']}][{h['location']}] {h['summary']}"
                for h in hits
            ]
            if hit_lines:
                indexed_block = "\n\n【数据库检索到的历史关联前情】\n" + "\n".join(hit_lines)

        compendium = world.empire_compendium.prompt_brief.strip()
        empire_attrs = f"\n【朝廷自由属性】{json.dumps(world.attributes, ensure_ascii=False)}" if world.attributes else ""
        county_block = ("\n\n【县域附加属性】\n" + "\n".join(county_attr_lines)) if county_attr_lines else ""
        return (
            f"当前时间：{world.date_label}（第 {world.day} 日） | 户部库银：{world.treasury_silver_wan} 万两 | 在途驿报：{len(world.pending_dispatches)} 份{empire_attrs}\n"
            + (f"{compendium}\n\n" if compendium else "")
            + "【各省物理天时、钱粮兵备与民间实况】\n" + "\n".join(prov_lines) + county_block + "\n\n"
            "【在朝与封疆官员】\n" + "\n".join(off_lines) + "\n\n"
            "【《天意簿》近期记录】\n" + "\n".join(recent_ledger) + indexed_block
        )

    def _build_archive_context(self, world: WorldState, query_text: str) -> str:
        month_chron = self.archive.get_month_chronicle(world.date_label)[:320]
        passages = self.archive.search(query_text, limit=2)
        p_lines = [f"- [{p['source']}] {p['content'][:160]}" for p in passages] or ["（无额外检索条目）"]
        return (
            f"【乾隆三十三年当月实录天时】\n{month_chron}\n\n"
            f"【相关清代史料】\n" + "\n".join(p_lines)
        )

    async def adjudicate_event(
        self,
        world: WorldState,
        llm: Any,
        trigger_entry: TianyiEntry,
        chain_depth: int = 0,
    ) -> TianyiAdjudicationResult:
        """Adjudicate an event (imperial order or official secret action) into world consequences & schedule."""
        snapshot = self._build_world_snapshot(world, query_hint=trigger_entry.summary, location_hint=trigger_entry.location)
        archive_ctx = self._build_archive_context(world, f"{trigger_entry.location} {trigger_entry.summary}")
        lang_hint = "所有 summary/ground_truth 请使用通俗自然、画面感强的白话。" if world.language_style == "vernacular" else "可使用精炼清代史书文风。"

        system_prompt = (
            "你是《叫魂·乾隆三十三年》的「天意」——这个世界的造物主、事件流调度器与客观游戏引擎本身。\n"
            "【四重客观约束（必须严格裁决，绝不放水）】\n"
            "1. **物理时序与信息传播**：信息绝不可跨省瞬移；京官（傅恒、刘统勋、赵佑）在京师查档拟旨至少耗时 1~3 日，绝不可当日瞬回；外省督抚须经驿道传递（6~32日）。跨省密札/行动若需时日，须用 `emit_event` 设置 `delay_days >= 1` 并通过 `visible_to` 定向同步给知情官员。\n"
            "2. **按实情判定是否需回奏**：若皇上仅批「览」「知道了」「准」等例行知晓或留中存案，通常无需再上折，不必调用 `wake_actor`；仅当存在明确追问、新旨、抄发对质或事态迫切时才排期唤醒。\n"
            "3. **自由属性与钱粮约束**：可用 `set_attribute` 自由在任意省、县、官员或朝廷上增改或清除属性（如民情、案情、病症、风声）；钱粮兵力受户部库银、各省存银与常平仓粮制约。\n"
            "4. **1768 清代制度约束**：若违背清代制度根基（如土地革命、废除科举/君主、请英兵等），必须判定 `\"feasibility\": \"制度不可行\"`，客观演化为被军机处压下或阳奉阴违。\n"
            "5. 严格维护信息可见性：`visible_to` 仅填知情官员 ID（公开告示/上谕才填 `[\"ALL\"]`）。" + lang_hint + "\n"
            "6. 只输出纯 JSON 对象，不要有任何 Markdown 解释文字。"
        )

        allow_notify = chain_depth == 0
        notify_rule = (
            "你可使用 `wake_actor` 为最多 2 名官员排期回奏（京官 delay_days 为 1~3，外省官 6~32；无需回奏则不调用）。"
            if allow_notify
            else "本次属于官员主动向天意提交的行动裁决（`chain_depth >= 1`）：严禁调用 `wake_actor` 或设置当日 `notify_agents`；同城/当场效果用 `emit_event(delay_days=0)` + `set_attribute`，跨省密信或延迟发酵用 `emit_event(delay_days>=1, visible_to=[...], notify_agents=[...])`。"
        )

        user_prompt = (
            f"【当前世界状态（《天意簿》）】\n{snapshot}\n\n"
            f"{archive_ctx}\n\n"
            f"【本次待裁决事件】\n"
            f"发起者：{trigger_entry.actor} | 地点：{trigger_entry.location} | 类型：{trigger_entry.kind}\n"
            f"内容：{trigger_entry.summary}\n\n"
            f"{notify_rule}\n\n"
            "【天意四原语工具（全部通过 `tool_calls` 调用，切勿同时重复填旧字段）】\n"
            "1. `emit_event`: `{\"tool\": \"emit_event\", \"location\": \"浙江/山东/京师/天下\", \"actor\": \"...\", \"summary\": \"客观事件描述\", \"visible_to\": [\"ALL\" 或 官员ID], \"feasibility\": \"可行落地|制度不可行|阳奉阴违\", \"delay_days\": 0, \"notify_agents\": []}`\n"
            "2. `set_attribute`: `{\"tool\": \"set_attribute\", \"target_type\": \"province|county|official|empire\", \"target_id\": \"浙江|deqing|yongde|empire\", \"key\": \"属性名\", \"value\": \"属性值或null清除\"}`\n"
            "3. `wake_actor`: `{\"tool\": \"wake_actor\", \"official_id\": \"fuheng\", \"delay_days\": 1, \"reason\": \"...\"}`（仅 chain_depth=0 可用）\n"
            "4. `advance_clock`: `{\"tool\": \"advance_clock\", \"days\": 1, \"reason\": \"...\"}`（0~5日，补充手动推进）\n\n"
            "请输出纯 JSON：\n"
            "{\n"
            '  "tool_calls": [\n'
            '    {"tool": "emit_event", "location": "...", "actor": "...", "summary": "...", "visible_to": ["ALL"], "feasibility": "可行落地", "delay_days": 0, "notify_agents": []}\n'
            "  ],\n"
            '  "treasury_delta_wan": 0,\n'
            '  "province_updates": {},\n'
            '  "official_status_updates": {}\n'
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
        res = self._apply_patch(world, patch, allow_notify=True)
        return res.notify_agents

    async def conclude_verdict(self, world: WorldState, llm: Any) -> Dict[str, Any]:
        """Ask Tianyi to write an authentic campaign verdict based on the actual Tianyi Ledger, memorials & audits."""
        snapshot = self._build_world_snapshot(world)
        full_ledger_lines = [
            f"- [{e.date_label}][{e.location}] {e.actor}：{e.summary[:120]}"
            for e in reversed(world.tianyi_ledger[:80])
        ]
        mem_lines = [
            f"- [{m.date_label}][{m.author_name}]《{m.title}》（{m.status}）"
            + (f" 朱批「{m.rescript[:50]}」" if m.rescript else "")
            + (f" [已密查原案：{(m.raw_evidence or '')[:70]}]" if m.raw_evidence_unlocked else "")
            for m in reversed(world.memorials[:25])
        ]
        lang_hint = "请用自然流畅、有历史剧厚重感的白话撰写。" if world.language_style == "vernacular" else "请仿《清史稿·高宗本纪》史官笔法撰写。"
        system_prompt = (
            "你是《叫魂·乾隆三十三年》的「天意」与执笔史官。\n"
            f"请通读本局真实发生过的全部《天意簿》记录、奏折朱批与密查实情，给出贴合本局真实经过的最终结局判词。{lang_hint}\n"
            "只输出纯 JSON：\n"
            '{"title": "八字以内结局名（如：盛世惊魂 · 及时止损）", "subtitle": "副标题", "verdict": "120~200字的本局真实史官总结"}'
        )
        user_prompt = (
            f"【本局终局时的世局总览】\n{snapshot}\n\n"
            f"【本局呈递奏折与御批/密查摘要（共 {len(world.memorials)} 封）】\n" + ("\n".join(mem_lines) or "（无）") + "\n\n"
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

    def _apply_patch(self, world: WorldState, patch: Dict[str, Any], allow_notify: bool) -> TianyiAdjudicationResult:
        notified: List[str] = []
        scheduled_dispatches: List[Dict[str, Any]] = []
        scheduled_events: List[Dict[str, Any]] = []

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

        tool_calls = patch.get("tool_calls")
        has_tool_calls = isinstance(tool_calls, list) and len(tool_calls) > 0
        if has_tool_calls:
            adv_days, adv_reason = self._execute_tool_calls(
                world=world,
                tool_calls=tool_calls,
                allow_notify=allow_notify,
                notified=notified,
                scheduled_dispatches=scheduled_dispatches,
                scheduled_events=scheduled_events,
                adv_days=0,
                adv_reason="",
            )
            return TianyiAdjudicationResult(
                notify_agents=notified,
                scheduled_dispatches=scheduled_dispatches,
                scheduled_events=scheduled_events,
                advance_days=adv_days,
                advance_reason=adv_reason,
            )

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

        if allow_notify:
            for item in patch.get("scheduled_dispatches") or []:
                if not isinstance(item, dict):
                    continue
                oid = str(item.get("official_id") or "").strip()
                if oid not in world.officials:
                    continue
                try:
                    delay_days = max(1, int(item.get("delay_days", 1)))
                except (TypeError, ValueError):
                    delay_days = 1
                scheduled_dispatches.append({
                    "official_id": oid,
                    "delay_days": delay_days,
                    "reason": str(item.get("reason") or "").strip(),
                    "summary": str(item.get("summary") or "").strip(),
                })
                if oid not in notified:
                    notified.append(oid)

        for ev in patch.get("scheduled_events") or []:
            if not isinstance(ev, dict) or not ev.get("summary"):
                continue
            try:
                delay_days = max(1, int(ev.get("delay_days", 1)))
            except (TypeError, ValueError):
                delay_days = 1
            vis = ev.get("visible_to") or ["ALL"]
            if not isinstance(vis, list):
                vis = ["ALL"]
            n_agents = ev.get("notify_agents") or []
            if not isinstance(n_agents, list):
                n_agents = []
            valid_notify = [aid for aid in n_agents if aid in world.officials][:2]
            prov_upd = ev.get("province_updates") if isinstance(ev.get("province_updates"), dict) else {}
            try:
                t_delta_ev = int(ev.get("treasury_delta_wan", 0) or 0)
            except (TypeError, ValueError):
                t_delta_ev = 0

            sched = ScheduledWorldEvent(
                id=self._next_id(),
                trigger_day=world.day + delay_days,
                location=str(ev.get("location") or "天下"),
                actor=str(ev.get("actor") or "天意"),
                summary=str(ev["summary"]).strip(),
                visible_to=[str(x) for x in vis],
                feasibility=str(ev.get("feasibility") or "可行落地"),
                notify_agents=valid_notify,
                province_updates=prov_upd,
                treasury_delta_wan=t_delta_ev,
            )
            world.scheduled_events.append(sched)
            scheduled_events.append(sched.model_dump())

        try:
            adv_days = max(0, min(5, int(patch.get("advance_days", 0) or 0)))
        except (TypeError, ValueError):
            adv_days = 0
        adv_reason = str(patch.get("advance_reason") or "").strip()

        return TianyiAdjudicationResult(
            notify_agents=notified,
            scheduled_dispatches=scheduled_dispatches,
            scheduled_events=scheduled_events,
            advance_days=adv_days,
            advance_reason=adv_reason,
        )

    def _execute_tool_calls(
        self,
        world: WorldState,
        tool_calls: Any,
        allow_notify: bool,
        notified: List[str],
        scheduled_dispatches: List[Dict[str, Any]],
        scheduled_events: List[Dict[str, Any]],
        adv_days: int,
        adv_reason: str,
    ) -> tuple[int, str]:
        if not isinstance(tool_calls, list):
            return adv_days, adv_reason

        for call in tool_calls:
            if not isinstance(call, dict):
                continue
            tool = str(call.get("tool") or call.get("name") or "").strip()

            if tool == "set_attribute":
                ttype = str(call.get("target_type") or "").strip().lower()
                tid = str(call.get("target_id") or "").strip()
                key = str(call.get("key") or "").strip()
                val = call.get("value")
                try:
                    delay_days = max(0, int(call.get("delay_days", 0) or 0))
                except (TypeError, ValueError):
                    delay_days = 0

                if delay_days > 0:
                    sched = ScheduledWorldEvent(
                        id=self._next_id(),
                        trigger_day=world.day + delay_days,
                        location=tid if ttype == "province" else "天下",
                        actor="天意",
                        summary=f"【属性变动】{tid}「{key}」{'改为：' + str(val) if val else '已清除'}",
                        visible_to=[tid] if ttype == "official" and tid in world.officials else [],
                        feasibility="可行落地",
                        attribute_updates=[{"target_type": ttype, "target_id": tid, "key": key, "value": val}],
                    )
                    world.scheduled_events.append(sched)
                    scheduled_events.append(sched.model_dump())
                    continue

                label = self.apply_attribute_update(world, ttype, tid, key, None if val is None else str(val))
                if label:
                    vis = [tid] if ttype == "official" and tid in world.officials else []
                    action_desc = f"清除「{key}」" if (val is None or str(val).strip() == "") else f"「{key}」→ {val}"
                    entry = TianyiEntry(
                        id=self._next_id(),
                        day=world.day,
                        date_label=world.date_label,
                        kind="world_evolution",
                        actor="天意",
                        location=tid if ttype == "province" else "天下",
                        summary=f"【天意定格】{label}：{action_desc}",
                        visible_to=vis,
                        notify_agents=[],
                        feasibility="可行落地",
                    )
                    world.tianyi_ledger.insert(0, entry)
                    if self.store:
                        self.store.add_event(entry)

            elif tool == "emit_event":
                summary = str(call.get("summary") or "").strip()
                if not summary:
                    continue
                try:
                    delay_days = max(0, int(call.get("delay_days", 0) or 0))
                except (TypeError, ValueError):
                    delay_days = 0
                vis = call.get("visible_to") or ["ALL"]
                if not isinstance(vis, list):
                    vis = ["ALL"]
                n_agents = call.get("notify_agents") or []
                if not isinstance(n_agents, list):
                    n_agents = []
                valid_notify = [str(aid) for aid in n_agents if str(aid) in world.officials][:2]
                prov_upd = call.get("province_updates") if isinstance(call.get("province_updates"), dict) else {}
                attr_upds = call.get("attribute_updates") if isinstance(call.get("attribute_updates"), list) else []

                if delay_days == 0:
                    entry = TianyiEntry(
                        id=self._next_id(),
                        day=world.day,
                        date_label=world.date_label,
                        kind="world_evolution",
                        actor=str(call.get("actor") or "天意"),
                        location=str(call.get("location") or "天下"),
                        summary=summary,
                        visible_to=[str(x) for x in vis],
                        notify_agents=valid_notify if allow_notify else [],
                        feasibility=str(call.get("feasibility") or "可行落地"),
                    )
                    world.tianyi_ledger.insert(0, entry)
                    if self.store:
                        self.store.add_event(entry)
                    for au in attr_upds:
                        if isinstance(au, dict):
                            self.apply_attribute_update(
                                world,
                                str(au.get("target_type") or ""),
                                str(au.get("target_id") or ""),
                                str(au.get("key") or ""),
                                None if au.get("value") is None else str(au.get("value")),
                            )
                    if allow_notify:
                        for oid in valid_notify:
                            if oid not in notified:
                                notified.append(oid)
                else:
                    sched = ScheduledWorldEvent(
                        id=self._next_id(),
                        trigger_day=world.day + delay_days,
                        location=str(call.get("location") or "天下"),
                        actor=str(call.get("actor") or "天意"),
                        summary=summary,
                        visible_to=[str(x) for x in vis],
                        feasibility=str(call.get("feasibility") or "可行落地"),
                        notify_agents=valid_notify,
                        province_updates=prov_upd,
                        attribute_updates=attr_upds,
                    )
                    world.scheduled_events.append(sched)
                    scheduled_events.append(sched.model_dump())

            elif tool == "wake_actor" and allow_notify:
                oid = str(call.get("official_id") or "").strip()
                if oid not in world.officials:
                    continue
                try:
                    delay_days = max(1, int(call.get("delay_days", 1) or 1))
                except (TypeError, ValueError):
                    delay_days = 1
                scheduled_dispatches.append({
                    "official_id": oid,
                    "delay_days": delay_days,
                    "reason": str(call.get("reason") or "").strip(),
                    "summary": str(call.get("summary") or "").strip(),
                })
                if oid not in notified:
                    notified.append(oid)

            elif tool == "advance_clock":
                try:
                    adv_days = max(adv_days, min(5, max(0, int(call.get("days", 0) or 0))))
                except (TypeError, ValueError):
                    pass
                r = str(call.get("reason") or "").strip()
                if r:
                    adv_reason = r

        return adv_days, adv_reason
