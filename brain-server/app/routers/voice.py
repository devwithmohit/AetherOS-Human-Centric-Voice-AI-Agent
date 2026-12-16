"""Real two-way voice endpoints: edge-tts synthesis and faster-whisper STT."""

import base64
import io
from typing import Any

import edge_tts
from fastapi import APIRouter, File, HTTPException, Response, UploadFile
from pydantic import BaseModel

from app.config import Settings, get_settings

router = APIRouter(prefix="/api", tags=["voice"])

_whisper_model: Any = None


class TTSRequest(BaseModel):
    text: str
    voice: str | None = None
    format: str = "mp3"  # "mp3" (raw audio/mpeg bytes) or "base64" (JSON)


async def synthesize_tts_bytes(text: str, voice: str) -> bytes:
    """Synthesize MP3 speech in memory via edge-tts without writing temp files."""
    communicate = edge_tts.Communicate(text=text, voice=voice)
    buffer = io.BytesIO()
    async for chunk in communicate.stream():
        if chunk.get("type") == "audio" and chunk.get("data"):
            buffer.write(chunk["data"])
    return buffer.getvalue()


async def synthesize_tts_base64(text: str, voice: str) -> str:
    """Return base64-encoded MP3 speech for WebSocket voice replies."""
    audio_bytes = await synthesize_tts_bytes(text=text, voice=voice)
    return base64.b64encode(audio_bytes).decode("ascii")


def _get_whisper_model(model_size: str) -> Any:
    """Lazy-load and cache the faster-whisper WhisperModel singleton."""
    global _whisper_model
    if _whisper_model is None:
        from faster_whisper import WhisperModel

        _whisper_model = WhisperModel(model_size, device="cpu", compute_type="int8")
    return _whisper_model


def transcribe_audio_bytes(audio_bytes: bytes, settings: Settings) -> dict[str, Any]:
    """Transcribe audio bytes using faster-whisper when enabled, else transparent fallback."""
    if not settings.ENABLE_LOCAL_WHISPER:
        return {
            "text": "",
            "transcript": "",
            "confidence": 0.0,
            "language": "en",
            "duration_ms": 0,
            "bytes_received": len(audio_bytes),
            "engine": "faster-whisper-disabled",
            "warning": "Local Whisper is disabled (ENABLE_LOCAL_WHISPER=false)",
        }

    model = _get_whisper_model(settings.WHISPER_MODEL_SIZE)
    segments, info = model.transcribe(io.BytesIO(audio_bytes), beam_size=5)
    transcript = " ".join(segment.text.strip() for segment in segments).strip()
    return {
        "text": transcript,
        "transcript": transcript,
        "confidence": float(getattr(info, "language_probability", 0.95) or 0.95),
        "language": getattr(info, "language", "en") or "en",
        "duration_ms": int((getattr(info, "duration", 0.0) or 0.0) * 1000),
        "bytes_received": len(audio_bytes),
        "engine": f"faster-whisper-{settings.WHISPER_MODEL_SIZE}",
    }


@router.post("/stt/transcribe")
async def transcribe_audio(
    file: UploadFile | None = File(default=None),
    audio: UploadFile | None = File(default=None),
) -> dict[str, Any]:
    """Speech-to-Text endpoint accepting either 'file' or 'audio' multipart field."""
    upload = file or audio
    if upload is None:
        raise HTTPException(
            status_code=422,
            detail="Missing audio upload: provide multipart field 'file' or 'audio'.",
        )
    audio_bytes = await upload.read()
    if not audio_bytes:
        raise HTTPException(status_code=400, detail="Uploaded audio file is empty.")
    settings = get_settings()
    return transcribe_audio_bytes(audio_bytes, settings)


@router.post("/tts/synthesize")
async def synthesize_speech(payload: TTSRequest) -> Response:
    """Text-to-Speech endpoint backed by edge-tts returning MP3 bytes or base64 JSON."""
    text = payload.text.strip()
    if not text:
        raise HTTPException(status_code=400, detail="Text for TTS synthesis cannot be empty.")

    settings = get_settings()
    voice = payload.voice or settings.TTS_DEFAULT_VOICE

    try:
        audio_bytes = await synthesize_tts_bytes(text=text, voice=voice)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"edge-tts synthesis failed: {exc}") from exc

    if payload.format == "base64":
        encoded = base64.b64encode(audio_bytes).decode("ascii")
        return Response(
            content=f'{{"audio_base64":"{encoded}","voice":"{voice}","content_type":"audio/mpeg"}}',
            media_type="application/json",
        )

    return Response(content=audio_bytes, media_type="audio/mpeg")
