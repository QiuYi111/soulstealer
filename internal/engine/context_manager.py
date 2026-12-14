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
                if m.author_id == official_id or official_id in m.forwarded_to:
                    private_list.append(m)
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

        if official.in_capital:
            prov_block = "【中枢视野】你身居京师，不直辖地方省县，外省实情皆赖公文、密档与私信传闻。"
            county_block = ""
        else:
            own_prov = world.tianyi_provinces.get(official.province)
            if own_prov:
                attr_lines = (
                    "\n- 天意附加属性：" + "；".join(f"{k}={v}" for k, v in own_prov.attributes.items())
                    if own_prov.attributes
                    else ""
                )
                prov_block = (
                    f"- 驻地省区：{own_prov.name}（{official.county or '省会'}）\n"
                    f"- 当地天时与驿路：{own_prov.weather} | 驿路：{own_prov.road_status}\n"
                    f"- 地方钱粮兵备：库银 {own_prov.silver_taels} 两 | 仓粮 {own_prov.grain_shi} 石 | 兵备：{own_prov.garrison}\n"
                    f"- 当地真实民情：{own_prov.ground_truth}\n"
                    f"- 民间流传谣言：{', '.join(own_prov.active_rumors) or '暂无'}"
                    + attr_lines
                )
            else:
                prov_block = f"- 驻地省区：{official.province}"

            is_county_magistrate = official.id in ("ruan_chenglin", "xu_shu", "wu_cheng", "wang_kai")
            county_info = (
                next(
                    (c for c in world.counties.values() if c.name == official.county or official.id in c.official_ids),
                    None,
                )
                if is_county_magistrate
                else None
            )
            if county_info and county_info.gazetteer_bio:
                c_attr = (
                    "\n【本县附加属性】" + "；".join(f"{k}={v}" for k, v in county_info.attributes.items())
                    if county_info.attributes
                    else ""
                )
                county_block = f"【驻地县情方志（{county_info.prefecture}{county_info.name}）】\n{county_info.gazetteer_bio}{c_attr}"
            else:
                county_block = ""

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

    @staticmethod
    def _build_rank_mandate(official: OfficialState) -> Tuple[str, str, str]:
        """Return (office_scope, raw_evidence_hint, secret_action_hint) grounded in Qing rank."""
        oid = official.id
        if oid in ("fuheng", "liutongxun"):
            return (
                "【官阶职掌】你乃军机处领班/入直大学士，位居中枢宰辅，职责在于统筹全国大局、拟定廷寄方略、考核参劾各省督抚大员、权衡征缅军需与朝廷刑名大政；具体州县勘验物证与大牢审讯概归地方督抚府县经手。",
                "60~120字的白话版军机处值房私下议事记录、同僚密谈或未敢直呈的真实盘算（供皇上密查核对）",
                "你在中枢层面的实际政治动作（50字以内，如私下知会同僚、压缓或催发廷寄、收集某督抚把柄；若无额外动作填‘无’）",
            )
        if oid == "zhao_you":
            return (
                "【官阶职掌】你任都察院掌道御史，职责在于风闻言事、弹劾不法大员、直陈民间疾苦与刑狱冤情，不兼地方行政与兵权。",
                "60~120字的白话版御史私下访查到的京师风闻、同乡士绅密信或案情疑点",
                "你在言官职权内的私下举措（50字以内，如联络台谏同僚、核查旧档；若无额外动作填‘无’）",
            )
        if oid in ("aligun", "you_bashi"):
            return (
                "【官阶职掌】你身负专差重任（阿里衮督办滇西征缅军务粮饷；尤拔世掌两淮盐政并兼察江南风声），一切奏对以本职军务/盐政大局为先。",
                "60~120字的白话版前线军营/盐运码头未敢明言的真实缺口与隐患",
                "你在本职专务内的实际调度（50字以内；若无额外动作填‘无’）",
            )
        if oid in ("yongde", "zhangbao", "funihan", "dingchang", "gaojin", "fang_guancheng"):
            return (
                "【官阶职掌】你乃一省或数省封疆大吏，职责在于统筹全省民情、督催知府知县办案、权衡漕运河防军需与同僚督抚间的利害周旋，具体提审录供皆行文府县办理。",
                "60~120字的白话版督抚衙门私下调阅的底层审讯底案、幕友密报或隐匿未报的实情",
                "你在本省职权内背地里采取的举措（50字以内，如密饬知府压下供词、催逼知县交犯、暗中放人或撤告示；若无额外动作填‘无’）",
            )
        return (
            "【官阶职掌】你乃七品亲民知县，具体经手升堂审讯、勘验物证、约束差役并应付督抚上宪催逼。",
            "60~120字的白话版本县大牢原始审讯笔录、用刑实况与差役索贿实情",
            "你在本县大牢或衙门内背地里采取的行动（50字以内，如夜审囚犯、改录口供、私放游僧；若无额外动作填‘无’）",
        )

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
        office_scope, raw_evidence_hint, secret_action_hint = cls._build_rank_mandate(official)
        if official.in_capital:
            postal_rule = "【京师办差节律】你身在京师，承旨后须经查档、同僚商议或核对部院文书方能具折覆奏（通常需1~3日），凡事须立足当前真实日期与已抵京的确凿文书。"
        elif official.id in ("aligun", "you_bashi"):
            postal_rule = f"【专差驿程与本职铁律】{official.province}距京师约 {dist_li} 华里，八百里驿传往返并地方调度动辄需 {roundtrip} 日上下。凡上奏须紧扣军务/盐政本职，以实事、粮饷/盐课数额与可裁断方案为主，严禁空洞滑跪。"
        else:
            postal_rule = f"【外省驿程周期与反“滑跪”实干铁律】{official.province}距京师约 {dist_li} 华里，八百里驿传往返并地方查办动辄需 {roundtrip} 日上下，绝不可因遭皇上申饬就只回一封“奴才/微臣知罪、请皇上放心”的空洞滑跪折！凡上奏必先在地方办出实质动作，以≥80%篇幅写明：连日已办成的具体举措、新查获的人证/口供矛盾/邻省线索，或两条利弊权衡的具体请旨方案；严禁无实质推进的空洞认错。面对圣怒须基于自身利害现实周旋（据律辩解、以漕运/军需/地方安稳反向进言、甩锅邻省或抛出下属顶罪），不得轻易放弃立场。"
        l1_text = (
            f"你是【{official.name}】，现任【{official.title}】（属{official.faction}，当前官职状态：{official.career_status}）。\n"
            f"【称谓铁律】上奏及面君须严格自称「{official.self_address}」，切勿混用「奴才」与「微臣」。\n"
            f"{office_scope}\n"
            f"{postal_rule}\n"
            + (f"【你的生平小传（截至乾隆三十三年）】\n{official.historical_bio}\n\n" if official.historical_bio else "")
            + f"【人设与仕途处境】\n{official.soul}\n\n"
            + (f"{prov_block}\n\n" if official.in_capital else f"【你所在省区的真实天时、钱粮兵备与民情（他省实情你并不完全知晓）】\n{prov_block}\n\n")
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
        attr_lines = [f"- {k}：{v}" for k, v in official.attributes.items()]

        l2_text = (
            "【唯有你知晓的隐秘内情（他官绝不知情）】\n" + "\n".join(secrets_lines) + "\n\n"
            + ("【你当前的暗中处境与附加属性（天意定格）】\n" + "\n".join(attr_lines) + "\n\n" if attr_lines else "")
            + "【你密闻或亲历的局部事实（《天意簿》私密记录，按时间顺序）】\n" + ("\n".join(priv_ledger) if priv_ledger else "（暂无）") + "\n\n"
            "【你经手或奉旨密阅的奏折与朱批（按时间顺序）】\n" + ("\n".join(priv_mem_lines) if priv_mem_lines else "（暂无）") + "\n\n"
            "【你的个人记忆轨迹】\n" + "\n".join(memory_lines)
        )

        # L3: Composable free-will action toolkit (TIANYI_ACTION + optional SEND_MEMORIAL + MEMORY_NOTE)
        l3_text = (
            f"【当前真实日期】{world.date_label}（第 {world.day} 日）\n"
            f"【本次触发事件】\n{trigger_event}\n\n"
            "【你的自由行动与组合工具箱】\n"
            "你不必每次都强行给皇上写奏折！请站在你的官阶职掌、立场与私心出发，自由组合以下工具（上折完全可选）：\n"
            "1. **工具一 · 向「天意爷」提交自由行动（`<TIANYI_ACTION>`，可提交 0~3 条）**：\n"
            f"   - {secret_action_hint}\n"
            "   - 你可自由描述任何举措（如：给某同僚或下属写密信、在军机处密会某大臣、派亲信查访/压案/放人、调拨银粮兵丁、张贴或撤除告示等）。\n"
            "   - 所有 `<TIANYI_ACTION>` 皆交给「天意」统一裁决：由天意决定能否发生、何时生效（同城当场或按驿程延迟），以及把消息注入给哪些知情官员的上下文。\n"
            "2. **工具二 · 上折 / 回奏皇帝（`<SEND_MEMORIAL>...</SEND_MEMORIAL>`，完全可选）**：\n"
            "   - 只有当你认为确有必要向皇上奏报、请旨、辩解或参劾时，才输出 `<SEND_MEMORIAL>` 块；若决定暂不惊动圣驾（例如仅给同僚写密信、暗中办差或静观其变），**直接省略 `<SEND_MEMORIAL>` 或输出 `<NO_MEMORIAL/>` 即可**。\n"
            "   - 若选择上折：必须文白两版兼备，正文须以≥80%篇幅写明实质进展、新证据或可裁断的具体方案，严禁空洞滑跪。\n"
            "3. **严守真实时序与信息边界**：凡外省发往京师或跨省调拨的文书、人犯、银饷，只有在上方公开事实或你经手密档中明确记载今日或此前已抵达者，方可视为已到；严禁虚构不存在的官职或提及你不知晓的他官密折。\n"
            "4. **工具三 · 记入个人记忆（`<MEMORY_NOTE>`，可选）**。\n\n"
            "【输出格式（按需组合以下 XML 标签）】\n"
            "<!-- 若有向天意提交的行动（可写 0~3 个，每条单独一个标签）： -->\n"
            "<TIANYI_ACTION>写明具体行动对象、内容与意图（如：给富尼汉写密信，嘱其暂缓起解蔡廷章，候东昌覆供核对后再议）</TIANYI_ACTION>\n\n"
            "<!-- 若决定暂不上折惊动皇上，输出 <NO_MEMORIAL/>；若决定上折，请完整输出： -->\n"
            "<SEND_MEMORIAL>\n"
            "  <CHANNEL>密折 或 明发奏折</CHANNEL>\n"
            "  <TITLE>15字以内的白话奏折标题</TITLE>\n"
            "  <CLASSICAL_TITLE>15字以内的清代文言奏折标题</CLASSICAL_TITLE>\n"
            "  <IMPRESSION_TAG>4字以内的呈报定调（如：奏称安谧 / 严查缉拿 / 急报获犯 / 联名劝谏）</IMPRESSION_TAG>\n"
            "  <CONTENT>140~220字的自然流畅白话奏折正文（保留皇上/奴才/微臣等称谓，严禁心理和神态描写）</CONTENT>\n"
            "  <CLASSICAL_CONTENT>140~220字的典雅清代奏折文言正文（与白话正文内容一致）</CLASSICAL_CONTENT>\n"
            f"  <RAW_EVIDENCE>{raw_evidence_hint}</RAW_EVIDENCE>\n"
            "  <CLASSICAL_RAW_EVIDENCE>60~120字的文言版底层真实记录/密情</CLASSICAL_RAW_EVIDENCE>\n"
            "</SEND_MEMORIAL>\n\n"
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
        office_scope, _, _ = cls._build_rank_mandate(official)
        compendium_brief = world.empire_compendium.prompt_brief.strip()
        system_prompt = (
            f"你正在大清乾清宫御前朝堂上奉旨奏对（当前时维：{world.date_label}，第 {world.day} 日）。你的身份是【{official.name}】（{official.title}，{official.faction}，状态：{official.career_status}）。\n"
            f"{office_scope}\n"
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
