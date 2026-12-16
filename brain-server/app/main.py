"""FastAPI application entry point for AetherOS Brain Server."""

from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.agent import AgentOrchestrator
from app.config import get_settings
from app.database import check_db_health, init_db
from app.models import create_session
from app.routers import bridge, voice


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialize SQLite schema on startup."""
    settings = get_settings()
    app.state.settings = settings
    app.state.db_path = settings.SQLITE_DB_PATH
    await init_db(app.state.db_path)
    yield


app = FastAPI(
    title=get_settings().APP_NAME,
    version=get_settings().APP_VERSION,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(voice.router)
app.include_router(bridge.router)


def _get_db_path() -> str:
    return getattr(app.state, "db_path", get_settings().SQLITE_DB_PATH)


@app.get("/health")
async def health_check() -> JSONResponse:
    """Return service and SQLite database health status."""
    settings = getattr(app.state, "settings", get_settings())
    db_ok = await check_db_health(_get_db_path())
    payload = {
        "status": "healthy" if db_ok else "degraded",
        "version": settings.APP_VERSION,
        "database": "connected" if db_ok else "disconnected",
    }
    return JSONResponse(status_code=200 if db_ok else 503, content=payload)


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket) -> None:
    """Primary bidirectional WebSocket for desktop-client chat, voice, and approvals."""
    await websocket.accept()
    settings = getattr(app.state, "settings", get_settings())
    db_path = _get_db_path()
    session = await create_session(db_path, client_type="desktop")
    orchestrator = AgentOrchestrator(settings=settings, db_path=db_path)

    await websocket.send_json({
        "type": "connection",
        "status": "connected",
        "session_id": session.id,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    })

    try:
        while True:
            payload = await websocket.receive_json()
            msg_type = payload.get("type", "")
            voice_reply = bool(payload.get("voice_reply", False))
            chosen_voice = payload.get("voice")

            if msg_type == "ping":
                await websocket.send_json({"type": "pong"})
                continue

            if msg_type in ("message", "text_input", "voice_input"):
                text = str(payload.get("text", "")).strip()
                if not text:
                    await websocket.send_json({
                        "type": "error",
                        "error": "Message 'text' cannot be empty.",
                    })
                    continue
                response = await orchestrator.handle_message(
                    session_id=session.id,
                    text=text,
                    voice_reply=voice_reply,
                    voice=chosen_voice,
                )
                response["timestamp"] = datetime.now(timezone.utc).isoformat()
                await websocket.send_json(response)
                continue

            if msg_type in ("approve", "reject"):
                action_id = str(payload.get("action_id", "")).strip()
                if not action_id:
                    await websocket.send_json({
                        "type": "error",
                        "error": "'action_id' is required for approval decisions.",
                    })
                    continue
                try:
                    response = await orchestrator.handle_approval(
                        session_id=session.id,
                        action_id=action_id,
                        approve=(msg_type == "approve"),
                        voice_reply=voice_reply,
                        voice=chosen_voice,
                    )
                    response["timestamp"] = datetime.now(timezone.utc).isoformat()
                    await websocket.send_json(response)
                except ValueError as exc:
                    await websocket.send_json({"type": "error", "error": str(exc)})
                continue

            await websocket.send_json({
                "type": "error",
                "error": f"Unsupported message type: '{msg_type}'.",
            })
    except WebSocketDisconnect:
        pass
