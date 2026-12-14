"""Context-aware Smart Mock LLM supporting Tianyi adjudication, vernacular/classical officials, and streaming debate."""

from __future__ import annotations

import asyncio
import json
from typing import AsyncGenerator, Dict, List


def _detect_speaker(system_prompt: str) -> str:
    for oid, name in [
        ("ruan_chenglin", "阮呈麟"),
        ("yongde", "永德"),
        ("zhangbao", "彰宝"),
        ("funihan", "富尼汉"),
        ("fuheng", "傅恒"),
        ("liutongxun", "刘统勋"),
        ("dingchang", "定长"),
        ("aligun", "阿里衮"),
        ("gaojin", "高晋"),
        ("xu_shu", "徐恕"),
        ("wu_cheng", "吴承"),
        ("wang_kai", "王楷"),
        ("zhao_you", "赵佑"),
        ("fang_guancheng", "方观承"),
        ("you_bashi", "尤拔世"),
    ]:
        if f"【{name}】" in system_prompt:
            return oid
    return "yongde"


class SmartMockLLM:
    """Offline fallback director supporting both Tianyi JSON patches and official responses."""

    def __init__(self) -> None:
        self._mem_seq: Dict[str, int] = {}
        self._court_seq: Dict[str, int] = {}

    async def complete(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.75,
        model: str | None = None,
    ) -> str:
        await asyncio.sleep(0.35)

        # 1) Tianyi Verdict
        if "执笔史官" in system_prompt:
            return json.dumps(
                {
                    "title": "乾隆三十三年 · 风波定谳",
                    "subtitle": "《天意簿》终局实录",
                    "verdict": "乾隆三十三年夏，江南剪辫风波自德清起祸，经御案朱批、粘杆处密查与乾清门当庭对质，官场隐瞒与酷刑逼供的真相终被层层剥开，天下复归安宁。",
                },
                ensure_ascii=False,
            )

        # 2) Tianyi Five-Day Evolution (Weather + Ground Truth)
        if "世界造物主与时间推进引擎" in system_prompt:
            return json.dumps(
                {
                    "entries": [
                        {
                            "location": "浙江",
                            "actor": "天时与民间",
                            "summary": "连日梅雨让德清修桥再度停工，茶馆里关于大牢夜审与剪辫的议论又热了起来。",
                            "visible_to": ["yongde", "ruan_chenglin"],
                            "notify_agents": ["ruan_chenglin"],
                        }
                    ],
                    "province_updates": {
                        "浙江": {"weather": "梅雨淅沥，水门河道涨水", "ground_truth": "桥工停歇，流言在茶馆酒肆间暗传。", "active_rumors": ["修桥打生桩", "大牢夜审未停"]},
                        "江苏": {"weather": "闷热无风，运河漕船滞行", "ground_truth": "苏城巡逻愈紧，外乡商旅颇感不安。", "active_rumors": ["剃头匠剪辫"]},
                        "山东": {"weather": "晴旱少雨，官道尘扬", "ground_truth": "沿运河逃荒流民增多，盘查严密。", "active_rumors": ["江南妖僧北窜"]},
                        "直隶": {"weather": "微云薄旱，京畿暂安", "ground_truth": "驿道客商偶有议论江南风波。", "active_rumors": []},
                    },
                },
                ensure_ascii=False,
            )

        # 3) Tianyi Single Event Adjudication
        if "客观游戏引擎本身" in system_prompt:
            if any(k in user_prompt for k in ["土地革命", "均分田地", "废除科举", "废除君主", "大英", "女皇", "洋人", "英国"]):
                return json.dumps(
                    {
                        "entries": [
                            {
                                "location": "京师",
                                "actor": "军机处",
                                "summary": "此旨完全违背乾隆三十三年清朝典制与时代根基，军机大臣傅恒、刘统勋大惊失色，联名将密旨压下未敢下发并急请圣安。",
                                "feasibility": "制度不可行",
                                "visible_to": ["fuheng", "liutongxun"],
                                "notify_agents": ["fuheng"],
                            }
                        ],
                        "scheduled_dispatches": [
                            {"official_id": "fuheng", "delay_days": 1, "reason": "军机处联名封驳密请圣安"}
                        ],
                        "scheduled_events": [],
                        "advance_days": 0,
                        "advance_reason": "",
                        "treasury_delta_wan": 0,
                        "province_updates": {},
                        "official_status_updates": {},
                    },
                    ensure_ascii=False,
                )

            if "辟谣" in user_prompt or "告示" in user_prompt:
                return json.dumps(
                    {
                        "entries": [
                            {
                                "location": "浙江",
                                "actor": "民间",
                                "summary": "杭州城门贴出辟谣告示后市井暂缓一息，但德清大牢仍未放人，百姓私下怀疑官府遮掩。",
                                "visible_to": ["ALL"],
                                "notify_agents": ["yongde"],
                            }
                        ],
                        "scheduled_dispatches": [
                            {"official_id": "yongde", "delay_days": 18, "reason": "浙江驿道往返覆奏民情"}
                        ],
                        "scheduled_events": [],
                        "advance_days": 0,
                        "advance_reason": "",
                        "province_updates": {
                            "浙江": {"ground_truth": "城门已贴辟谣告示，但德清大牢仍押着李阿二，百姓将信将疑。", "active_rumors": ["官府辟谣却不放人"]}
                        },
                        "official_status_updates": {},
                    },
                    ensure_ascii=False,
                )

            return json.dumps(
                {
                    "entries": [
                        {
                            "location": "浙江",
                            "actor": "地方官府",
                            "summary": "圣旨或官府行动已落地，地方衙役连夜加紧盘查，风声迅速传开。",
                            "visible_to": ["yongde", "ruan_chenglin"],
                            "notify_agents": [],
                        }
                    ],
                    "scheduled_dispatches": [],
                    "scheduled_events": [],
                    "advance_days": 0,
                    "advance_reason": "",
                    "province_updates": {},
                    "official_status_updates": {},
                },
                ensure_ascii=False,
            )

        # 4) Official Agent Response (always dual-language)
        oid = _detect_speaker(system_prompt)
        seq = self._mem_seq.get(oid, 0)
        self._mem_seq[oid] = seq + 1

        if oid == "yongde":
            return (
                "<CHANNEL>密折</CHANNEL>\n"
                "<TITLE>浙江遵旨清查并稳住地方民心折</TITLE>\n"
                "<CLASSICAL_TITLE>密奏遵旨清查并安抚浙省民情折</CLASSICAL_TITLE>\n"
                "<IMPRESSION_TAG>奏称稳妥</IMPRESSION_TAG>\n"
                "<CONTENT>皇上，奴才永德跪奏：奴才已经遵照皇上的意思派人在杭州、德清一带张贴安民告示、澄清谣言，同时也盯紧各府继续排查可疑人等，绝不敢敷衍塞责，请皇上放心。</CONTENT>\n"
                "<CLASSICAL_CONTENT>浙江巡抚奴才永德谨密奏：钦遵圣谕，奴才已饬杭、湖各属遍贴安民告示以息讹言，复严密躧缉可疑之徒，断不敢稍存怠玩，伏乞圣明洞鉴。</CLASSICAL_CONTENT>\n"
                "<RAW_EVIDENCE>【密查实录】永德表面贴了告示，私下却派亲信叮嘱德清知县：千万别把李阿二放出去，免得露馅。</RAW_EVIDENCE>\n"
                "<CLASSICAL_RAW_EVIDENCE>【军机密查】永德明发告示安民，暗则密饬德清令严押李阿二，毋使走漏风声。</CLASSICAL_RAW_EVIDENCE>\n"
                "<SECRET_ACTION>暗中吩咐德清知县阮呈麟把李阿二严密看管起来，对外只说正在核实</SECRET_ACTION>\n"
                "<MEMORY_NOTE>表面遵旨安民，暗地严防德清大牢走漏风声</MEMORY_NOTE>"
            )
        if oid == "funihan":
            return (
                "<CHANNEL>密折</CHANNEL>\n"
                "<TITLE>山东核查口供并请各省交出名册折</TITLE>\n"
                "<CLASSICAL_TITLE>密陈东省复讯供词并请移送江浙案卷折</CLASSICAL_TITLE>\n"
                "<IMPRESSION_TAG>急报互参</IMPRESSION_TAG>\n"
                "<CONTENT>皇上，奴才富尼汉奏报：山东抓到的乞丐确实供出了浙江和尚，单靠贴告示恐怕压不住谣言。请皇上准许把在押人犯解送京城，让江浙也把花名册和原案口供交出来对质！</CONTENT>\n"
                "<CLASSICAL_CONTENT>山东巡抚奴才富尼汉谨密奏：济宁所获流丐供指浙僧甚确，恐非一纸告示所能弭息。仰恳天恩准将要犯解京，并敕江浙督抚移送案卷对质。</CLASSICAL_CONTENT>\n"
                "<RAW_EVIDENCE>【密查实录】蔡廷章在济宁大牢伤势恶化，仍未说出具体寺院住址。</RAW_EVIDENCE>\n"
                "<CLASSICAL_RAW_EVIDENCE>【军机密查】蔡廷章于济宁狱中伤重垂危，仍未能指实寺院所在。</CLASSICAL_RAW_EVIDENCE>\n"
                "<SECRET_ACTION>派人沿山东运河码头继续盘查江南口音流丐</SECRET_ACTION>\n"
                "<MEMORY_NOTE>不附和浙省太平之说，咬定祸源在江南</MEMORY_NOTE>"
            )
        if oid == "fuheng":
            return (
                "<CHANNEL>密折</CHANNEL>\n"
                "<TITLE>军机处奏请保重圣躬并彻查地方折</TITLE>\n"
                "<CLASSICAL_TITLE>军机处谨陈成法并请严饬督抚彻查折</CLASSICAL_TITLE>\n"
                "<IMPRESSION_TAG>直谏严查</IMPRESSION_TAG>\n"
                "<CONTENT>皇上，奴才傅恒谨奏：军机处收到御旨后深感此事干系重大，大清自有成法查办内政，万不可轻信荒诞传闻或惊动外夷。当务之急仍是严饬永德、彰宝限期破案！</CONTENT>\n"
                "<CLASSICAL_CONTENT>领班军机大臣奴才傅恒谨密奏：奴才跪读圣谕，窃惟天朝自有典章查办奸宄，断不可轻涉外夷。目下唯当严饬永德、彰宝限期破案。</CLASSICAL_CONTENT>\n"
                "<RAW_EVIDENCE>【密查实录】傅恒与刘统勋在军机处连夜商议，决定暂缓执行非常规旨意。</RAW_EVIDENCE>\n"
                "<CLASSICAL_RAW_EVIDENCE>【军机密查】傅恒、刘统勋于军机直庐连夜密议，暂压怪旨未发。</CLASSICAL_RAW_EVIDENCE>\n"
                "<SECRET_ACTION>在军机处暂压非常规旨意，同时加紧催促江浙督抚回奏</SECRET_ACTION>\n"
                "<MEMORY_NOTE>稳住朝局，力主严查江浙督抚</MEMORY_NOTE>"
            )
        self_addr = (
            "奴才"
            if oid in {"yongde", "zhangbao", "funihan", "fuheng", "gaojin", "dingchang", "aligun", "you_bashi"}
            else "微臣"
        )
        classical_addr = "奴才" if self_addr == "奴才" else "臣"
        return (
            "<CHANNEL>密折</CHANNEL>\n"
            "<TITLE>遵旨覆核地方案情续报折</TITLE>\n"
            "<CLASSICAL_TITLE>谨遵圣谕覆核地方案情续奏折</CLASSICAL_TITLE>\n"
            "<IMPRESSION_TAG>严密核办</IMPRESSION_TAG>\n"
            f"<CONTENT>皇上，{self_addr}谨遵圣谕连夜提审相关人证，并将沿途卡汛盘查得更加严密，一有确切眉目立刻再行驰奏。</CONTENT>\n"
            f"<CLASSICAL_CONTENT>{classical_addr}谨遵圣谕，连夜提讯人证并严密盘诘水陆卡汛，一俟得实，即行驰奏。</CLASSICAL_CONTENT>\n"
            "<RAW_EVIDENCE>【密查实录】地方衙门连夜复审在押人员，大堂灯火彻夜未熄。</RAW_EVIDENCE>\n"
            "<CLASSICAL_RAW_EVIDENCE>【军机密查】地方有司连夜熬审在押人犯，公堂灯火达旦。</CLASSICAL_RAW_EVIDENCE>\n"
            "<SECRET_ACTION>连夜复审在押人犯并封锁大牢消息</SECRET_ACTION>\n"
            "<MEMORY_NOTE>奉旨复审，力求自保</MEMORY_NOTE>"
        )

    async def stream(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.8,
        model: str | None = None,
    ) -> AsyncGenerator[str, None]:
        oid = _detect_speaker(system_prompt)
        seq = self._court_seq.get(oid, 0)
        self._court_seq[oid] = seq + 1

        speeches: Dict[str, List[str]] = {
            "fuheng": [
                "启奏皇上，奴才以为江南割辫叫魂一案断不可轻看。眼下边庭军务吃紧，若地方官再遮遮掩掩，反倒助长邪风。不如严饬江浙限期核实拿办。",
                "启奏皇上，刘统勋所言虽重律例，然目下人心易动，若一味宽纵，恐地方有司观望推诿。",
            ],
            "liutongxun": [
                "启奏皇上，微臣核过数省口供，山东江苏所指多系刑求攀咬，连寺院方位都对不上。若不严禁妄拿无辜，三月之后天下大牢皆是冤民。",
                "启奏皇上，查办妖言自当拿获首恶，唯须在密谕中明书查无实据者据实奏闻，不加罪责。",
            ],
            "zhao_you": [
                "微臣赵佑启奏皇上：近闻杭苏各属为凑拿人犯，差役藉端索贿，百姓剃头亦心惊胆战。恳请圣明敕令严禁酷刑株连，以安江南民生。",
            ],
            "fang_guancheng": [
                "启奏皇上，直隶顺天、保定一带虽有南来流言风声，微臣已饬沿河州县稳妥巡防，永定河防汛亦照常紧守，请皇上放心。",
            ],
            "yongde": [
                "奴才永德启奏皇上：春间德清修桥之案系乡民私怨，事后奴才已严饬各属密查，绝非敢存心粉饰，伏乞圣鉴。",
            ],
            "gaojin": [
                "奴才高晋启奏皇上：两江漕运繁重，苏州、江宁商旅云集。查拿妖言固须严密，亦当稳住市井人心，不可令商船停滞。",
            ],
            "zhangbao": [
                "奴才彰宝启奏皇上：江苏游方僧道甚众，奴才已严防浙省边界并督同吴县知县核查保甲，一有确供即刻驰奏。",
            ],
            "funihan": [
                "奴才富尼汉启奏皇上：山东沿运河已盘获可疑流丐数名，口供多指源自江浙，请旨敕令两省移送案卷核对。",
            ],
            "dingchang": [
                "奴才定长启奏皇上：湖广江汉水路要冲已加派巡检盘查，目下两湖尚属安谧，亦正催办川滇军需转运。",
            ],
            "aligun": [
                "奴才阿里衮自云南永昌军前奏对：滇西瘴雨将至，征缅大军粮饷骡马正急，唯愿腹地安稳，勿误军机。",
            ],
            "you_bashi": [
                "奴才尤拔世启奏皇上：两淮盐课解京如期，唯近闻扬州水陆码头亦有流言，奴才已饬盐捕营严防私贩滋事。",
            ],
            "ruan_chenglin": [
                "微臣阮呈麟叩奏皇上：德清修桥谣言之案，微臣当日确系依律审结，绝无纵容妖党之心，实系地方讹传愈演愈烈。",
            ],
            "xu_shu": [
                "微臣徐恕启奏皇上：杭州仁和城厢寺观众多，微臣已连日暗访保甲，实未见所谓剪辫妖术，唯恐民众惊疑生变。",
            ],
            "wu_cheng": [
                "微臣吴承启奏皇上：苏州吴县人烟稠密，奉巡抚严令已逐坊核查剃头匠与外乡游僧，不敢稍有疏漏。",
            ],
            "wang_kai": [
                "微臣王楷启奏皇上：东昌聊城扼运河咽喉，南来流民甚众，微臣正逐一核对口供，务求不枉不纵。",
            ],
        }
        pool = speeches.get(oid, speeches["yongde"])
        text = pool[seq % len(pool)]
        pos = 0
        while pos < len(text):
            step = 3 if pos + 3 <= len(text) else len(text) - pos
            yield text[pos : pos + step]
            pos += step
            await asyncio.sleep(0.025)
