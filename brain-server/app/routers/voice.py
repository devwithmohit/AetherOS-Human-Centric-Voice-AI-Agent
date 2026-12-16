"""Voice endpoints (STT & TTS) compatible with desktop-client."""

from fastapi import APIRouter, File, UploadFile
from pydantic import BaseModel

router = APIRouter(prefix="/api", tags=["voice"])


class TTSRequest(BaseModel):
    text: str
    voice: str = "en-US-AriaNeural"


@router.post("/stt/transcribe")
async def transcribe_audio(file: UploadFile = File(...)) -> dict:
    """Speech-to-Text endpoint (interface ready for faster-whisper)."""
    audio_bytes = await file.read()
    return {
        "text": "",
        "transcript": "",
        "confidence": 1.0,
        "language": "en",
        "duration_ms": 0,
        "bytes_received": len(audio_bytes),
        "engine": "faster-whisper-stub",
    }


@router.post("/tts/synthesize")
async def synthesize_speech(payload: TTSRequest) -> dict:
    """Text-to-Speech endpoint (interface ready for edge-tts)."""
    return {
        "audioUrl": "",
        "text": payload.text,
        "voice": payload.voice,
        "engine": "edge-tts-stub",
    }
