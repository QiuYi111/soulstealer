"""FastAPI web server and SSE event bus for Soulstealer v2."""

from __future__ import annotations

import asyncio
import json
from typing import List, Literal, Optional

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from internal.engine.context_manager import ContextAssembler
from internal.engine.llm_async import get_resource_root
from internal.engine.simulator import GameEngine


WEB_DIR = get_resource_root() / "web"
WEB_DIR.mkdir(parents=True, exist_ok=True)


class RescriptRequest(BaseModel):
    rescript: str = Field(..., min_length=1)
    forward_to: List[str] = Field(default_factory=list)


class EdictRequest(BaseModel):
    edict_type: Literal["crackdown", "lenient"]
    text: str = ""


class CourtStartRequest(BaseModel):
    participants: List[str] = Field(default_factory=lambda: ["fuheng", "liutongxun"])
    topic: str = "议江南割辫叫魂案查办方略"
    disclosed_memorial_ids: List[str] = Field(default_factory=list)


class CourtSummonRequest(BaseModel):
    official_id: str


class CourtInterjectRequest(BaseModel):
    content: str = Field(..., min_length=1)
    disclose_memorial_id: Optional[str] = None
    quoted_speaker: Optional[str] = None
    quoted_excerpt: Optional[str] = None


class CourtDecreeRequest(BaseModel):
    target_id: str
    action: Literal["reprimand", "dismiss", "praise"]


class SaveRequest(BaseModel):
    slot: str = ""


class LLMModeRequest(BaseModel):
    mode: Literal["auto", "live", "mock"]


class LanguageRequest(BaseModel):
    style: Literal["vernacular", "classical"]


class LLMConfigRequest(BaseModel):
    provider: Literal["openai", "anthropic"] = "openai"
    base_url: str = ""
    api_key: Optional[str] = None
    model: str = ""
    clear_api_key: bool = False


def create_app(engine: Optional[GameEngine] = None) -> FastAPI:
    app = FastAPI(title="叫魂 Soulstealer — 乾隆模拟器 v2")
    app.state.engine = engine or GameEngine()

    if WEB_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(WEB_DIR)), name="static")

    @app.get("/")
    async def index() -> FileResponse:
        index_path = WEB_DIR / "index.html"
        if not index_path.exists():
            raise HTTPException(status_code=404, detail="web/index.html not found")
        return FileResponse(index_path)

    @app.get("/dev")
    async def dev_console() -> FileResponse:
        dev_path = WEB_DIR / "dev.html"
        if not dev_path.exists():
            raise HTTPException(status_code=404, detail="web/dev.html not found")
        return FileResponse(dev_path)

    @app.get("/api/state")
    async def get_state() -> dict:
        """Emperor-visible state ONLY (Tianyi Ledger & ground truth stripped)."""
        eng: GameEngine = app.state.engine
        return eng.get_player_view()

    @app.get("/api/dev/state")
    async def get_dev_state() -> dict:
        """Developer God-view state including full Tianyi Ledger, weather & ground truth."""
        eng: GameEngine = app.state.engine
        return eng.world.model_dump()

    @app.post("/api/reset")
    async def reset_world() -> dict:
        eng: GameEngine = app.state.engine
        eng.reset()
        return eng.get_player_view()

    @app.post("/api/memorials/{memorial_id}/read")
    async def read_memorial(memorial_id: str) -> dict:
        eng: GameEngine = app.state.engine
        try:
            m = eng.mark_read(memorial_id)
            return m.model_dump()
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.post("/api/memorials/{memorial_id}/audit")
    async def audit_memorial(memorial_id: str) -> dict:
        eng: GameEngine = app.state.engine
        try:
            m = eng.audit_memorial(memorial_id)
            return {"memorial": m.model_dump(), "ap": eng.world.ap}
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/memorials/{memorial_id}/rescript")
    async def rescript_memorial(memorial_id: str, req: RescriptRequest) -> dict:
        eng: GameEngine = app.state.engine
        try:
            m = eng.submit_rescript(memorial_id, req.rescript, req.forward_to)
            return {"memorial": m.model_dump(), "pending_tasks": eng.world.pending_tasks}
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.post("/api/memorials/{memorial_id}/archive")
    async def archive_memorial(memorial_id: str) -> dict:
        eng: GameEngine = app.state.engine
        try:
            m = eng.archive_memorial(memorial_id)
            return {"memorial": m.model_dump(), "state": eng.get_player_view()}
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.post("/api/edict")
    async def issue_edict(req: EdictRequest) -> dict:
        eng: GameEngine = app.state.engine
        text = eng.issue_public_edict(req.edict_type, req.text)
        return {"edict": text, "world": eng.get_player_view()}

    @app.post("/api/advance")
    async def advance_turn() -> dict:
        eng: GameEngine = app.state.engine
        eng.advance_turn()
        return eng.get_player_view()

    @app.post("/api/conclude")
    async def conclude_campaign() -> dict:
        eng: GameEngine = app.state.engine
        ending = await eng.conclude_campaign()
        return {"ending": ending, "world": eng.get_player_view()}

    @app.get("/api/tianyi/reveal")
    async def tianyi_reveal() -> dict:
        eng: GameEngine = app.state.engine
        try:
            return eng.get_tianyi_reveal()
        except PermissionError as e:
            raise HTTPException(status_code=403, detail=str(e))

    @app.get("/api/saves")
    async def list_saves() -> dict:
        eng: GameEngine = app.state.engine
        return {"saves": eng.list_saves()}

    @app.post("/api/save")
    async def save_game(req: SaveRequest) -> dict:
        eng: GameEngine = app.state.engine
        return eng.save_game(req.slot)

    @app.post("/api/load/{slot}")
    async def load_game(slot: str) -> dict:
        eng: GameEngine = app.state.engine
        try:
            eng.load_game(slot)
            return eng.get_player_view()
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.post("/api/dev/llm_mode")
    async def set_llm_mode(req: LLMModeRequest) -> dict:
        eng: GameEngine = app.state.engine
        world = eng.set_llm_mode(req.mode)
        return {"llm_mode": world.llm_mode, "last_llm_source": world.last_llm_source}

    @app.post("/api/language")
    async def set_language_style(req: LanguageRequest) -> dict:
        eng: GameEngine = app.state.engine
        world = eng.set_language_style(req.style)
        return {"language_style": world.language_style}

    @app.get("/api/settings/llm")
    async def get_llm_settings() -> dict:
        eng: GameEngine = app.state.engine
        return eng.llm.get_public_config()

    @app.post("/api/settings/llm")
    async def update_llm_settings(req: LLMConfigRequest) -> dict:
        eng: GameEngine = app.state.engine
        return eng.llm.configure(
            provider=req.provider,
            base_url=req.base_url,
            api_key=req.api_key,
            model=req.model,
            clear_api_key=req.clear_api_key,
            persist=True,
        )

    @app.post("/api/settings/llm/test")
    async def test_llm_settings(req: LLMConfigRequest) -> dict:
        eng: GameEngine = app.state.engine
        return await eng.llm.test_connection(
            provider=req.provider,
            base_url=req.base_url,
            api_key=req.api_key,
            model=req.model,
        )

    @app.get("/api/context/{official_id}")
    async def inspect_context(official_id: str) -> dict:
        eng: GameEngine = app.state.engine
        if official_id not in eng.world.officials:
            raise HTTPException(status_code=404, detail=f"Official {official_id} not found")
        ctx = ContextAssembler.build_official_context(
            eng.world,
            official_id,
            trigger_event="（御案透视镜实时预览：当前若降旨垂询该臣，其可见上下文如下）",
        )
        return {
            "official_id": ctx["official_id"],
            "official_name": ctx["official_name"],
            "official_title": ctx["official_title"],
            "layers": ctx["debug_layers"],
        }

    @app.get("/api/events")
    async def sse_events():
        eng: GameEngine = app.state.engine
        q = eng.subscribe()

        async def event_stream():
            try:
                yield f"data: {json.dumps({'type': 'connected'}, ensure_ascii=False)}\n\n"
                while True:
                    try:
                        evt = await asyncio.wait_for(q.get(), timeout=20.0)
                        yield f"data: {json.dumps(evt, ensure_ascii=False)}\n\n"
                    except asyncio.TimeoutError:
                        yield ": keepalive\n\n"
            finally:
                eng.unsubscribe(q)

        return StreamingResponse(
            event_stream(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )

    @app.post("/api/court/summon")
    async def summon_court_official(req: CourtSummonRequest) -> dict:
        eng: GameEngine = app.state.engine
        try:
            off = eng.summon_to_capital(req.official_id)
            return {"ok": True, "official": off.model_dump()}
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/court/return")
    async def return_court_official(req: CourtSummonRequest) -> dict:
        eng: GameEngine = app.state.engine
        try:
            off = eng.return_to_post(req.official_id)
            return {"ok": True, "official": off.model_dump()}
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/court/start")
    async def start_court(req: CourtStartRequest) -> dict:
        eng: GameEngine = app.state.engine
        try:
            court = eng.start_court(req.participants, req.topic, req.disclosed_memorial_ids)
            return court.model_dump()
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/court/stream")
    async def stream_court(rounds: int = Query(default=2, ge=1, le=6)):
        eng: GameEngine = app.state.engine
        return StreamingResponse(
            eng.stream_court_turns(count=rounds),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )

    @app.post("/api/court/interject")
    async def interject_court(req: CourtInterjectRequest) -> dict:
        eng: GameEngine = app.state.engine
        try:
            court = eng.add_emperor_interjection(
                req.content,
                req.disclose_memorial_id,
                quoted_speaker=req.quoted_speaker,
                quoted_excerpt=req.quoted_excerpt,
            )
            return court.model_dump()
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/court/decree")
    async def decree_court(req: CourtDecreeRequest) -> dict:
        eng: GameEngine = app.state.engine
        try:
            court = eng.court_decree(req.target_id, req.action)
            return court.model_dump()
        except (ValueError, KeyError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/court/close")
    async def close_court() -> dict:
        eng: GameEngine = app.state.engine
        entry = eng.close_court(spawn_background=True)
        return {"ok": True, "archived": entry is not None}

    @app.get("/api/dossier/official/{official_id}")
    async def get_official_dossier(official_id: str) -> dict:
        eng: GameEngine = app.state.engine
        try:
            return eng.get_official_dossier(official_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.get("/api/dossier/location/{province}")
    async def get_location_dossier(province: str, county: Optional[str] = Query(default=None)) -> dict:
        eng: GameEngine = app.state.engine
        return eng.get_location_dossier(province, county_id=county)

    @app.get("/api/dossier/empire")
    async def get_empire_dossier() -> dict:
        eng: GameEngine = app.state.engine
        return eng.get_empire_dossier()

    return app


app = create_app()
