"""Four-layer Context isolation and assembly over the Tianyi Ledger Event Bus."""

from __future__ import annotations

from typing import Any, Dict, List, Tuple
from internal.engine.models import (
    PROVINCE_POST_LI,
    CourtTurn,
    Memorial,
    OfficialState,
    WorldState,
    estimate_roundtrip_days,
)


def _format_memorial_brief(m: Memorial) -> str:
    rescript_part = f" | 皇帝朱批：{m.rescript}" if m.rescript else ""
    return f"[{m.id}][{m.date_label}][{m.channel}] {m.author_name}({m.author_title})《{m.title}》：{m.content[:140]}...{rescript_part}"


class ContextAssembler:
    """Builds strictly isolated 4-layer contexts for each official Agent."""

    @staticmethod
    def _visible_memorials_for_official(world: WorldState, official_id: str) -> tuple[List[Memorial], List[Memorial]]:
        public_list: List[Memorial] = []
        private_list: List[Memorial] = []
        for m in world.memorials:
            if m.channel == "明发奏折":
                public_list.append(m)
            elif m.author_id == official_id or official_id in m.forwarded_to:
                private_list.append(m)
        return public_list, private_list

    @classmethod
    def _build_grounding_blocks(
        cls,
        world: WorldState,
        official: OfficialState,
    ) -> Tuple[str, str, str, str]:
        """Return shared (economy_line, prov_block, county_block, rel_block) for prompt injection."""
        econ_detail = world.empire_compendium.national_economy.strip()
        economy_line = f"户部实存库银约 {world.treasury_silver_wan} 万两。" + (f" {econ_detail}" if econ_detail else "")

        own_prov = world.tianyi_provinces.get(official.province)
        prov_block = (
            f"- 驻地省区：{own_prov.name}（{official.county or '省会'}）\n"
            f"- 当地天时与驿路：{own_prov.weather} | 驿路：{own_prov.road_status}\n"
            f"- 地方钱粮兵备：库银 {own_prov.silver_taels} 两 | 仓粮 {own_prov.grain_shi} 石 | 兵备：{own_prov.garrison}\n"
            f"- 当地真实民情：{own_prov.ground_truth}\n"
            f"- 民间流传谣言：{', '.join(own_prov.active_rumors) or '暂无'}"
            if own_prov
            else f"- 驻地省区：{official.province}"
        )

        county_info = next(
            (c for c in world.counties.values() if c.name == official.county or official.id in c.official_ids),
            None,
        )
        county_block = (
            f"【驻地县情方志（{county_info.prefecture}{county_info.name}）】\n{county_info.gazetteer_bio}"
            if county_info and county_info.gazetteer_bio
            else ""
        )

        sup_line = (
            f"- 直属上宪：{world.officials[official.superior_id].name}（{world.officials[official.superior_id].title}）"
            if official.superior_id and official.superior_id in world.officials
            else "- 直属上宪：直达天听（直奏御前）"
        )
        rel_lines = [sup_line] + [
            f"- 对 {world.officials[k].name if k in world.officials else k}：{v}"
            for k, v in official.relationships.items()
        ]
        rel_block = "\n".join(rel_lines)
        return economy_line, prov_block, county_block, rel_block

    @classmethod
    def build_official_context(
        cls,
        world: WorldState,
        official_id: str,
        trigger_event: str,
    ) -> Dict[str, Any]:
        """Build 4-layer isolated prompt + structured debug layers (no fake scalar stats)."""
        official: OfficialState = world.officials[official_id]
        public_memorials, private_memorials = cls._visible_memorials_for_official(world, official_id)

        # L0: Public world state (shared across all officials; stored newest-first, so slice [:N] and reverse chronologically)
        public_ledger = [
            f"- [{e.date_label}][{e.location}] {e.summary}"
            for e in reversed([e for e in world.tianyi_ledger if "ALL" in e.visible_to][:12])
        ]
        public_mem_lines = [
            _format_memorial_brief(m) for m in reversed(public_memorials[:8])
        ] or ["（暂无公开明发奏折）"]
        compendium_brief = world.empire_compendium.prompt_brief.strip()
        economy_line, prov_block, county_block, rel_block = cls._build_grounding_blocks(world, official)
        l0_text = (
            f"当前时维：{world.date_label}（第 {world.day} 日）。\n"
            + (f"{compendium_brief}\n" if compendium_brief else "")
            + f"【大清国库与财赋底盘】{economy_line}\n\n"
            + "【朝廷与天下公开事实（《天意簿》按时间顺序）】\n" + ("\n".join(public_ledger) if public_ledger else "（暂无新增公开大事）") + "\n\n"
            "【近期明发奏折（各省督抚均可见，按时间顺序）】\n" + "\n".join(public_mem_lines)
        )

        # L1: Identity, historical bio, relationships, and ONLY own province's ground truth & weather
        dist_li = PROVINCE_POST_LI.get(official.province, 2400)
        roundtrip = estimate_roundtrip_days(official.province, in_capital=official.in_capital, urgent=True)
        postal_rule = (
            "【京官奏对周期】你身在京师，可每日面君或随时递折，但亦须言之有物、拿出实策，严禁空洞敷衍。"
            if official.in_capital
            else f"【外省驿程周期与反“滑跪”实干铁律】{official.province}距京师约 {dist_li} 华里，八百里驿传往返并地方查办动辄需 {roundtrip} 日上下，绝不可因遭皇上申饬就只回一封“奴才/微臣知罪、请皇上放心”的空洞滑跪折！凡上奏必先在地方办出实质动作，以≥80%篇幅写明：连日已办成的具体举措、新查获的人证/口供矛盾/邻省线索，或两条利弊权衡的具体请旨方案；严禁无实质推进的空洞认错。面对圣怒须基于自身利害现实周旋（据律辩解、以漕运/军需/地方安稳反向进言、甩锅邻省或抛出下属顶罪），不得轻易放弃立场。"
        )
        l1_text = (
            f"你是【{official.name}】，现任【{official.title}】（属{official.faction}，当前官职状态：{official.career_status}）。\n"
            f"【称谓铁律】上奏及面君须严格自称「{official.self_address}」，切勿混用「奴才」与「微臣」。\n"
            f"{postal_rule}\n"
            + (f"【你的生平小传（截至乾隆三十三年五月）】\n{official.historical_bio}\n\n" if official.historical_bio else "")
            + f"【人设与仕途处境】\n{official.soul}\n\n"
            f"【你所在省区的真实天时、钱粮兵备与民情（他省实情你并不完全知晓）】\n{prov_block}\n\n"
            + (f"{county_block}\n\n" if county_block else "")
            + f"【统属关系与官场利害】\n{rel_block}"
        )

        # L2: Strictly isolated private knowledge (only own / forwarded memorials & visible Tianyi entries)
        priv_ledger = [
            f"- [{e.date_label}][{e.location}] {e.summary}"
            for e in reversed([e for e in world.tianyi_ledger if "ALL" not in e.visible_to and official_id in e.visible_to][:12])
        ]

        priv_mem_lines: List[str] = []
        for m in reversed(private_memorials[:8]):
            tag = "你呈递的密折" if m.author_id == official_id else f"皇上特旨转递给你的【{m.author_name}】密折"
            res = f"\n  └─ 皇上朱批：{m.rescript}" if m.rescript else ""
            raw = ""
            if m.raw_evidence and (m.author_id == official_id or (m.raw_evidence_unlocked and official_id in m.forwarded_to)):
                raw = f"\n  └─ 底层原案实情：{m.raw_evidence}"
            priv_mem_lines.append(f"- [{m.id}][{tag}]《{m.title}》：{m.content}{res}{raw}")

        secrets_lines = [f"- {s}" for s in official.private_secrets] or ["（暂无隐秘内情）"]
        memory_lines = [f"- {mem}" for mem in official.memory[-10:]] or ["（暂无近期记忆）"]

        l2_text = (
            "【唯有你知晓的隐秘内情（他官绝不知情）】\n" + "\n".join(secrets_lines) + "\n\n"
            "【你密闻或亲历的局部事实（《天意簿》私密记录，按时间顺序）】\n" + ("\n".join(priv_ledger) if priv_ledger else "（暂无）") + "\n\n"
            "【你经手或奉旨密阅的密折与朱批（按时间顺序）】\n" + ("\n".join(priv_mem_lines) if priv_mem_lines else "（暂无）") + "\n\n"
            "【你的个人记忆轨迹】\n" + "\n".join(memory_lines)
        )

        # L3: Immediate task + dual-language output tags (both vernacular & classical)
        l3_text = (
            f"【本次触发事件】\n{trigger_event}\n\n"
            "【回复规则与格式要求】\n"
            "1. 严格站在你的立场与私心出发：你可以真实执行皇命、阳奉阴违、甩锅邻省、参劾同僚、抛出下属顶罪或暗中灭口/放人；**严禁空洞滑跪认错，正文须以≥80%篇幅汇报实质进展、新证据或可裁断的具体方案**。\n"
            "2. 严禁虚构不存在的官职人物，严禁提及你不知道的他官未公开密折。\n"
            "3. 必须承接你此前的奏折、皇上朱批、现行政策与个人记忆，保持前后文逻辑一致，不得无故推翻或遗忘前事。\n"
            "4. **必须文白两版兼备**：每一份奏折都要在单次回复中同时提供「白话版」与「清代文言版」（语义完全对应），以便皇上随时切换阅览。\n"
            "5. `<SECRET_ACTION>` 必须写明具体可被《天意簿》裁决并改变局势的地面行动（严禁填空话）。\n"
            "6. 必须严格使用以下 XML 标签格式输出：\n"
            "<CHANNEL>密折 或 明发奏折</CHANNEL>\n"
            "<TITLE>15字以内的白话奏折标题</TITLE>\n"
            "<CLASSICAL_TITLE>15字以内的清代文言奏折标题</CLASSICAL_TITLE>\n"
            "<IMPRESSION_TAG>4字以内的呈报定调（如：奏称安谧 / 严查缉拿 / 急报获犯 / 联名劝谏）</IMPRESSION_TAG>\n"
            "<CONTENT>140~220字的自然流畅白话奏折正文（保留皇上/奴才/微臣等称谓，严禁心理和神态描写）</CONTENT>\n"
            "<CLASSICAL_CONTENT>140~220字的典雅清代奏折文言正文（与白话正文内容一致）</CLASSICAL_CONTENT>\n"
            "<RAW_EVIDENCE>60~120字的白话版底层真实审讯/地方记录（供皇上密查核对）</RAW_EVIDENCE>\n"
            "<CLASSICAL_RAW_EVIDENCE>60~120字的文言版底层真实审讯/地方记录</CLASSICAL_RAW_EVIDENCE>\n"
            "<SECRET_ACTION>你背地里实际下令采取的地面行动（50字以内，如‘暗令德清知县夜审李阿二别留活口’或‘在城门张贴辟谣告示并释放剃头匠’；若无额外行动填‘无’）</SECRET_ACTION>\n"
            "<MEMORY_NOTE>一句话记入你自己的记忆</MEMORY_NOTE>"
        )

        return {
            "official_id": official_id,
            "official_name": official.name,
            "official_title": official.title,
            "system_prompt": f"{l1_text}\n\n{l0_text}\n\n{l2_text}",
            "user_prompt": l3_text,
            "debug_layers": {
                "L0_public": l0_text,
                "L1_identity": l1_text,
                "L2_private": l2_text,
                "L3_trigger": l3_text,
                "visible_private_memorial_ids": [m.id for m in private_memorials],
            },
        }

    @classmethod
    def build_court_context(
        cls,
        world: WorldState,
        speaker_id: str,
        participants: List[str],
        transcript: List[CourtTurn],
        disclosed_memorial_ids: List[str],
        topic: str,
    ) -> Dict[str, str]:
        """Build fast, sharp debate context for live court confrontation."""
        official = world.officials[speaker_id]
        _, private_memorials = cls._visible_memorials_for_official(world, speaker_id)

        mem_map = {m.id: m for m in world.memorials}
        disclosed_lines = []
        for mid in disclosed_memorial_ids:
            m = mem_map.get(mid)
            if m:
                raw_note = f"\n  [皇上亮出的原案实情]：{m.raw_evidence}" if (m.raw_evidence_unlocked and m.raw_evidence) else ""
                disclosed_lines.append(f"- 《{m.title}》（{m.author_name}）：{m.content[:220]}{raw_note}")

        other_names = [world.officials[pid].name for pid in participants if pid != speaker_id and pid in world.officials]

        transcript_lines = []
        for t in transcript[-10:]:
            prefix = "【圣上天语】" if t.role == "emperor" else f"【{t.speaker_name}({t.speaker_title})】"
            quote_note = (
                f" [引用 {t.quoted_speaker}：「{t.quoted_excerpt}」]"
                if t.quoted_speaker and t.quoted_excerpt
                else ""
            )
            transcript_lines.append(f"{prefix}{quote_note}：{t.content}")

        own_priv = [f"- {s}" for s in official.private_secrets] + [
            f"- 自己密折[{m.id}]：{m.title}" for m in private_memorials if m.author_id == speaker_id
        ]
        court_public_ledger = [
            f"- [{e.date_label}][{e.location}] {e.summary}"
            for e in reversed([e for e in world.tianyi_ledger if "ALL" in e.visible_to][:10])
        ]
        court_priv_ledger = [
            f"- [{e.date_label}][{e.location}] {e.summary}"
            for e in reversed([e for e in world.tianyi_ledger if "ALL" not in e.visible_to and speaker_id in e.visible_to][:8])
        ]
        economy_line, prov_block, county_block, rel_block = cls._build_grounding_blocks(world, official)

        court_style = (
            "【语言风格：白话】请使用庄重而清晰的清代朝堂白话口语（保留‘启奏皇上 / 奴才 / 微臣 / 某大人’等称谓）。"
            if world.language_style == "vernacular"
            else "【语言风格：文言】言辞须庄重得体、符合清代大臣御前奏对文言口吻。"
        )
        compendium_brief = world.empire_compendium.prompt_brief.strip()
        system_prompt = (
            f"你正在大清乾清宫御前朝堂上奉旨奏对。你的身份是【{official.name}】（{official.title}，{official.faction}，状态：{official.career_status}）。\n"
            + (f"{compendium_brief}\n" if compendium_brief else "")
            + f"【大清国库与财赋底盘】{economy_line}\n"
            + (f"【你的生平小传】{official.historical_bio}\n" if official.historical_bio else "")
            + f"【人设与立场】{official.soul}\n"
            f"【今日御前议题】{topic}\n"
            f"【同在殿上的臣僚】{', '.join(other_names)}\n"
            f"【你驻地省区实情与钱粮兵备】\n{prov_block}\n"
            + (f"{county_block}\n" if county_block else "")
            + f"【统属关系与官场利害】\n{rel_block}\n"
            "【朝廷与天下近期实录（《天意簿》公开事实）】\n" + ("\n".join(court_public_ledger) if court_public_ledger else "（暂无）") + "\n"
            "【唯有你知悉的私密动态】\n" + ("\n".join(court_priv_ledger) if court_priv_ledger else "（暂无）") + "\n"
            "【你私下掌握的内情（不可轻易自曝短处）】\n" + ("\n".join(own_priv) if own_priv else "（无）") + "\n\n"
            "【皇上摆在御案上的公开证物/奏折】\n" + ("\n".join(disclosed_lines) if disclosed_lines else "（暂无指定证物）") + "\n\n"
            "【御前体统与奏对规则（必须严格遵守）】\n"
            f"1. **恪守朝堂礼仪**：面对圣上须恭敬自称「{official.self_address}」（切勿混用「奴才」与「微臣」），先简明奏明你对该议题的实情或管见，皇上垂询什么便据实答复什么，静候圣裁。\n"
            "2. **严禁无端喧哗互喷**：御前失仪乃大罪！即使与同僚意见相左，也只能向皇上委婉陈述利害、以律例和地方实情进言，绝不可市井争吵或指名破口大骂。\n"
            "3. **仅输出纯口头台词**：严禁任何括号动作、神态或心理描写；保持句子完整收束，勿半途而废。\n"
            "4. **@ 点名机制**：若你确需就某项具体实情请殿上同僚补充说明或回应，可在句中使用 `@姓名`（如 `@刘统勋`、`@傅恒`）；若无必要则直接面奏皇上即可，勿滥用 `@`。\n"
            f"5. {court_style} 篇幅控制在 80~160 字之间，言简意赅。"
        )

        has_emperor_turn = any(t.role == "emperor" for t in transcript)
        transcript_block = "\n".join(transcript_lines) if transcript_lines else "（朝堂初启，百官肃立，皇上尚未发问。）"
        turn_instruction = (
            f"现在轮到你【{official.name}】依圣上垂询据实奏对（80~160字，恪守礼仪，纯台词）："
            if has_emperor_turn
            else f"朝堂初启，尚无圣上追问。请【{official.name}】恭敬起奏，简陈你对今日议题的看法或地方要情，静候皇上垂询（80~140字，勿与同僚争吵）："
        )
        user_prompt = (
            f"当前御前起居注实录：\n{transcript_block}\n\n"
            f"{turn_instruction}"
        )
        return {"system_prompt": system_prompt, "user_prompt": user_prompt}
