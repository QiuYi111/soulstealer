"""Domain models for the Tianyi Event-Bus architecture (zero scalar stats)."""

from __future__ import annotations

import math
from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field


PROVINCE_POST_LI: Dict[str, int] = {
    "直隶": 330,
    "山东": 930,
    "江苏": 2400,
    "浙江": 3100,
    "湖广": 2950,
    "云南": 6200,
}


def estimate_roundtrip_days(
    province: str,
    *,
    in_capital: bool = False,
    urgent: bool = True,
    weather_delay: int = 0,
) -> int:
    """Compute realistic Qing postal-road round-trip + local handling days from Beijing."""
    if in_capital:
        return 0
    dist_li = PROVINCE_POST_LI.get(province, 2400)
    speed_li = 450 if urgent else 350
    one_way = math.ceil(dist_li / speed_li)
    local_work = 1 if dist_li <= 500 else (4 if dist_li >= 5000 else 3)
    return 2 * one_way + local_work + max(0, weather_delay)


ChannelType = Literal["明发奏折", "密折"]
MemorialCategory = Literal["危机", "互参", "常政", "反击"]
MemorialStatus = Literal["unread", "read", "rescripted", "archived"]
CareerStatus = Literal["在任", "戴罪立功", "革职拿问"]
LLMMode = Literal["auto", "live", "mock"]
LanguageStyle = Literal["vernacular", "classical"]


class OfficialState(BaseModel):
    id: str
    name: str
    title: str
    province: str
    county: str = ""
    faction: str
    self_address: Literal["奴才", "微臣"] = "微臣"
    superior_id: Optional[str] = None
    avatar_char: str = "官"
    portrait: str = ""
    historical_bio: str = ""
    emperor_dossier_bio: str = ""
    soul: str
    private_secrets: List[str] = Field(default_factory=list)
    relationships: Dict[str, str] = Field(default_factory=dict)
    career_status: CareerStatus = "在任"
    in_capital: bool = False
    summon_arrive_day: Optional[int] = None
    memory: List[str] = Field(default_factory=list)
    attributes: Dict[str, str] = Field(default_factory=dict)


class CountyDossier(BaseModel):
    """Emperor-visible county/prefecture gazetteer & local impression."""

    id: str
    name: str
    province: str
    prefecture: str
    x: float = 50.0
    y: float = 50.0
    gazetteer_bio: str
    official_ids: List[str] = Field(default_factory=list)
    known_tag: str = "暂安"
    known_summary: str = ""
    attributes: Dict[str, str] = Field(default_factory=dict)


class EmpireCompendium(BaseModel):
    """1768 historical backdrop, Emperor Qianlong's biography, and institutional memory."""

    emperor_bio: str = ""
    dynasty_context: str = ""
    national_economy: str = ""
    emperor_relationships: Dict[str, str] = Field(default_factory=dict)
    current_crises: str = ""
    prompt_brief: str = ""


class ProvinceTruth(BaseModel):
    """Objective ground truth + physical resources managed solely by Tianyi (hidden from Emperor)."""

    name: str
    weather: str
    road_status: str = "畅通"
    silver_taels: int = 120000
    grain_shi: int = 80000
    garrison: str = "绿营常备"
    ground_truth: str
    active_rumors: List[str] = Field(default_factory=list)
    attributes: Dict[str, str] = Field(default_factory=dict)


class ProvinceImpression(BaseModel):
    """What the Emperor thinks is happening based on memorials received."""

    name: str
    status_tag: str
    summary: str
    province_bio: str = ""


class TianyiEntry(BaseModel):
    """Unified event-bus record in the Tianyi Ledger (《天意簿》)."""

    id: str
    day: int
    date_label: str
    kind: Literal["imperial_order", "official_action", "world_evolution", "weather"] = "world_evolution"
    actor: str
    location: str
    summary: str
    visible_to: List[str] = Field(default_factory=lambda: ["ALL"])
    notify_agents: List[str] = Field(default_factory=list)
    feasibility: str = "可行落地"


class CourierDispatch(BaseModel):
    """Pending post-road courier delivery to an out-of-capital or in-capital official."""

    id: str
    target_official_id: str
    deliver_day: int
    summary: str
    reason: str = ""
    category: MemorialCategory = "危机"
    reply_to_id: Optional[str] = None
    ledger_entry_id: Optional[str] = None


class ScheduledWorldEvent(BaseModel):
    """Delayed world event scheduled by Tianyi to materialize on a future day."""

    id: str
    trigger_day: int
    location: str
    actor: str
    summary: str
    visible_to: List[str] = Field(default_factory=lambda: ["ALL"])
    feasibility: str = "可行落地"
    notify_agents: List[str] = Field(default_factory=list)
    province_updates: Dict[str, Any] = Field(default_factory=dict)
    attribute_updates: List[Dict[str, Any]] = Field(default_factory=list)
    treasury_delta_wan: int = 0


class Memorial(BaseModel):
    id: str
    day: int
    date_label: str
    author_id: str
    author_name: str
    author_title: str
    channel: ChannelType = "明发奏折"
    category: MemorialCategory = "常政"
    title: str
    content: str
    raw_evidence: Optional[str] = None
    classical_title: Optional[str] = None
    classical_content: Optional[str] = None
    classical_raw_evidence: Optional[str] = None
    raw_evidence_unlocked: bool = False
    forwarded_to: List[str] = Field(default_factory=list)
    rescript: Optional[str] = None
    status: MemorialStatus = "unread"
    is_new: bool = True
    reply_to_id: Optional[str] = None


class CourtTurn(BaseModel):
    speaker_id: str
    speaker_name: str
    speaker_title: str
    avatar_char: str
    faction: str
    role: Literal["official", "emperor"] = "official"
    content: str
    quoted_speaker: Optional[str] = None
    quoted_excerpt: Optional[str] = None
    mentions: List[str] = Field(default_factory=list)


class CourtSessionState(BaseModel):
    active: bool = False
    topic: str = ""
    participants: List[str] = Field(default_factory=list)
    disclosed_memorial_ids: List[str] = Field(default_factory=list)
    transcript: List[CourtTurn] = Field(default_factory=list)
    streaming_speaker_id: Optional[str] = None


class WorldState(BaseModel):
    day: int = 1
    date_label: str = "乾隆三十三年五月初一"
    ap: int = 4
    max_ap: int = 6
    treasury_silver_wan: int = 6800
    turn_rescripted_count: int = 0
    audit_count: int = 0
    rescript_count: int = 0
    confront_count: int = 0
    campaign_concluded: bool = False
    llm_mode: LLMMode = "auto"
    language_style: LanguageStyle = "vernacular"
    last_llm_source: str = "ready"
    officials: Dict[str, OfficialState] = Field(default_factory=dict)
    counties: Dict[str, CountyDossier] = Field(default_factory=dict)
    empire_compendium: EmpireCompendium = Field(default_factory=EmpireCompendium)
    emperor_provinces: Dict[str, ProvinceImpression] = Field(default_factory=dict)
    tianyi_provinces: Dict[str, ProvinceTruth] = Field(default_factory=dict)
    tianyi_ledger: List[TianyiEntry] = Field(default_factory=list)
    attributes: Dict[str, str] = Field(default_factory=dict)
    pending_dispatches: List[CourierDispatch] = Field(default_factory=list)
    scheduled_events: List[ScheduledWorldEvent] = Field(default_factory=list)
    memorials: List[Memorial] = Field(default_factory=list)
    ending: Optional[Dict[str, Any]] = None
    routine_index: int = 0
    pending_tasks: int = 0
    court: CourtSessionState = Field(default_factory=CourtSessionState)
