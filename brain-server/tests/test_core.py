"""Core pytest suite for AetherOS Brain Server."""

import asyncio
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
import pytest

from app.config import Settings
from app.database import init_db
from app.main import app
from app.models import (
    ApprovalStatus,
    get_chat_history,
    get_pending_approval,
    get_pending_clarification,
)
from app.safety_gate import Decision, SafetyGate


class _FakeCommunicate:
    """Offline mock for edge_tts.Communicate yielding synthetic MP3 frame bytes."""

    def __init__(self, text: str, voice: str) -> None:
        self.text = text
        self.voice = voice

    async def stream(self):
        yield {"type": "audio", "data": b"ID3\x03\x00\x00\x00\x00\x00\x00fake-mp3-audio"}


@pytest.fixture
def isolated_client(tmp_path: Path):
    """Provide a TestClient backed by a fresh temporary SQLite database."""
    db_file = str(tmp_path / "test_brain.db")
    test_settings = Settings(
        SQLITE_DB_PATH=db_file,
        GEMINI_API_KEY="",
        ENABLE_LOCAL_WHISPER=False,
    )
    app.state.settings = test_settings
    app.state.db_path = db_file

    asyncio.run(init_db(db_file))
    with TestClient(app) as client:
        app.state.settings = test_settings
        app.state.db_path = db_file
        asyncio.run(init_db(db_file))
        yield client, db_file


def test_health_endpoint(isolated_client):
    """GET /health returns 200 and reports SQLite DB connected."""
    client, _ = isolated_client
    resp = client.get("/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "healthy"
    assert data["database"] == "connected"


def test_websocket_conversation_stores_messages_in_sqlite(isolated_client):
    """WebSocket /ws stores user and assistant messages in SQLite and replies."""
    client, db_file = isolated_client
    with client.websocket_connect("/ws") as ws:
        conn_msg = ws.receive_json()
        assert conn_msg["type"] == "connection"
        assert conn_msg["status"] == "connected"
        session_id = conn_msg["session_id"]

        ws.send_json({"type": "message", "text": "Hello AetherOS, what can you do?"})
        reply = ws.receive_json()
        assert reply["type"] == "assistant_message"
        assert reply["requires_approval"] is False
        assert reply["blocked"] is False
        assert reply["clarification_needed"] is False
        assert "AetherOS" in reply["text"]

    history = asyncio.run(get_chat_history(db_file, session_id))
    assert len(history) == 2
    assert history[0].role == "user"
    assert history[0].content == "Hello AetherOS, what can you do?"
    assert history[1].role == "assistant"


def test_safety_gate_blocks_windows_system_settings_and_registry():
    """SafetyGate immediately blocks Windows system settings, registry, and admin edits."""
    gate = SafetyGate()

    blocked_inputs = [
        ("OS_ACTION", "Open regedit and edit HKEY_LOCAL_MACHINE\\SOFTWARE"),
        ("WINDOWS_SYSTEM_SETTINGS", "Change Windows system settings for firewall"),
        ("SYSTEM_CONTROL", "Run ms-settings:windowsupdate and disable Windows Defender"),
        ("ADMIN_COMMAND", "powershell -Verb RunAs net user admin /add"),
        ("SYSTEM_SHUTDOWN", "shutdown /s /t 0"),
    ]

    for action_type, raw_text in blocked_inputs:
        result = gate.evaluate_action(action_type=action_type, target=raw_text, raw_text=raw_text)
        assert result.decision == Decision.BLOCK, f"Expected BLOCK for: {raw_text}"


@pytest.mark.asyncio
async def test_safety_gate_pending_to_approved_state_machine(tmp_path: Path):
    """SafetyGate enforces PENDING -> APPROVED transition and blocks double resolution."""
    db_file = str(tmp_path / "gate.db")
    await init_db(db_file)
    gate = SafetyGate()

    eval_result = gate.evaluate_action("WHATSAPP_SEND", target="Alice", raw_text="Send WhatsApp to Alice")
    assert eval_result.decision == Decision.REQUIRE_APPROVAL

    pending = await gate.request_approval(
        db_path=db_file,
        session_id="sess-1",
        action_type="WHATSAPP_SEND",
        target="Alice",
        payload={"message": "Hi Alice"},
        prompt_text="Approve sending WhatsApp message to Alice?",
    )
    assert pending.status == ApprovalStatus.PENDING
    assert await gate.verify_approved(db_file, pending.action_id) is False

    approved = await gate.resolve_approval(db_file, pending.action_id, approve=True)
    assert approved.status == ApprovalStatus.APPROVED
    assert await gate.verify_approved(db_file, pending.action_id) is True

    with pytest.raises(ValueError, match="already 'APPROVED'"):
        await gate.resolve_approval(db_file, pending.action_id, approve=False)


def test_websocket_hitl_approval_flow_and_windows_block(isolated_client):
    """WebSocket /ws enforces PENDING -> APPROVED for WhatsApp and blocks Windows settings."""
    client, db_file = isolated_client
    with client.websocket_connect("/ws") as ws:
        _ = ws.receive_json()

        ws.send_json({"type": "message", "text": "Open regedit and modify Windows registry"})
        blocked_reply = ws.receive_json()
        assert blocked_reply["blocked"] is True
        assert blocked_reply["requires_approval"] is False

        ws.send_json({"type": "message", "text": "Send a WhatsApp message to Bob saying hello"})
        approval_prompt = ws.receive_json()
        assert approval_prompt["requires_approval"] is True
        assert approval_prompt["status"] == "PENDING"
        action_id = approval_prompt["action_id"]

        record_before = asyncio.run(get_pending_approval(db_file, action_id))
        assert record_before is not None
        assert record_before.status == ApprovalStatus.PENDING

        ws.send_json({"type": "approve", "action_id": action_id})
        approved_reply = ws.receive_json()
        assert approved_reply["status"] == "APPROVED"
        assert approved_reply["executed"] is True

        record_after = asyncio.run(get_pending_approval(db_file, action_id))
        assert record_after is not None
        assert record_after.status == ApprovalStatus.APPROVED


def test_tts_synthesize_returns_valid_mp3_bytes_and_ws_audio(isolated_client):
    """POST /api/tts/synthesize and voice_reply=true return valid MP3 audio (mocked edge_tts)."""
    client, _ = isolated_client

    with patch("app.routers.voice.edge_tts.Communicate", _FakeCommunicate):
        resp = client.post(
            "/api/tts/synthesize",
            json={"text": "Hello from AetherOS", "voice": "en-IN-NeerjaNeural"},
        )
        assert resp.status_code == 200
        assert resp.headers["content-type"] == "audio/mpeg"
        assert resp.content.startswith(b"ID3")

        with client.websocket_connect("/ws") as ws:
            _ = ws.receive_json()
            ws.send_json({
                "type": "message",
                "text": "Hello",
                "voice_reply": True,
                "voice": "en-IN-NeerjaNeural",
            })
            reply = ws.receive_json()
            assert reply["type"] == "assistant_message"
            assert isinstance(reply["audio_base64"], str) and len(reply["audio_base64"]) > 0


def test_websocket_mid_task_clarification_and_hands_free_voice_approval(isolated_client):
    """Incomplete WhatsApp command triggers clarification, then hands-free 'haan bhej do' approves."""
    client, db_file = isolated_client
    with client.websocket_connect("/ws") as ws:
        conn_msg = ws.receive_json()
        session_id = conn_msg["session_id"]

        # 1. Incomplete WhatsApp command -> clarification_needed: True
        ws.send_json({"type": "message", "text": "WhatsApp par message bhej do"})
        clarify_1 = ws.receive_json()
        assert clarify_1["clarification_needed"] is True
        assert clarify_1["requires_approval"] is False
        assert asyncio.run(get_pending_clarification(db_file, session_id)) is not None

        # 2. Provide recipient -> still needs message body
        ws.send_json({"type": "message", "text": "Rahul"})
        clarify_2 = ws.receive_json()
        assert clarify_2["clarification_needed"] is True

        # 3. Provide message body -> transitions to PENDING approval
        ws.send_json({"type": "message", "text": "Meeting 5 baje hai"})
        approval_msg = ws.receive_json()
        assert approval_msg["clarification_needed"] is False
        assert approval_msg["requires_approval"] is True
        assert approval_msg["status"] == "PENDING"
        action_id = approval_msg["action_id"]
        assert asyncio.run(get_pending_clarification(db_file, session_id)) is None

        # 4. Hands-free voice/text confirmation -> APPROVED in SQLite
        ws.send_json({"type": "message", "text": "haan bhej do"})
        approved_msg = ws.receive_json()
        assert approved_msg["status"] == "APPROVED"
        assert approved_msg["executed"] is True
        assert approved_msg["action_id"] == action_id

        record = asyncio.run(get_pending_approval(db_file, action_id))
        assert record is not None
        assert record.status == ApprovalStatus.APPROVED


def test_hands_free_voice_rejection_cancels_pending_approval(isolated_client):
    """Saying 'cancel' resolves the latest PENDING approval as REJECTED."""
    client, db_file = isolated_client
    with client.websocket_connect("/ws") as ws:
        _ = ws.receive_json()

        ws.send_json({"type": "message", "text": "Send a WhatsApp message to Alice saying hi"})
        approval_msg = ws.receive_json()
        action_id = approval_msg["action_id"]
        assert approval_msg["status"] == "PENDING"

        ws.send_json({"type": "message", "text": "cancel"})
        rejected_msg = ws.receive_json()
        assert rejected_msg["status"] == "REJECTED"
        assert rejected_msg["executed"] is False

        record = asyncio.run(get_pending_approval(db_file, action_id))
        assert record is not None
        assert record.status == ApprovalStatus.REJECTED


def test_stt_and_bridge_endpoints(isolated_client):
    """STT fallback and bridge status endpoint respond cleanly."""
    client, _ = isolated_client

    stt_resp = client.post(
        "/api/stt/transcribe",
        files={"file": ("recording.webm", b"fake-audio-bytes", "audio/webm")},
    )
    assert stt_resp.status_code == 200
    assert stt_resp.json()["engine"] == "faster-whisper-disabled"

    bridge_resp = client.get("/api/bridge/status")
    assert bridge_resp.status_code == 200
    assert bridge_resp.json()["connected"] is False


def test_end_to_end_bridge_whatsapp_read_and_approved_send(isolated_client):
    """End-to-end brain-server <-> /ws/bridge flow: read works directly; send requires APPROVED."""
    client, db_file = isolated_client

    with client.websocket_connect("/ws/bridge") as bridge_ws:
        bridge_hello = bridge_ws.receive_json()
        assert bridge_hello["type"] == "bridge_connected"

        status_resp = client.get("/api/bridge/status")
        assert status_resp.json()["connected"] is True

        with client.websocket_connect("/ws") as user_ws:
            _ = user_ws.receive_json()

            # 1. Safe WhatsApp Read -> dispatches whatsapp_read directly over /ws/bridge
            user_ws.send_json({
                "type": "message",
                "text": "WhatsApp par koi naya message aaya hai kya?",
            })
            cmd_read = bridge_ws.receive_json()
            assert cmd_read["type"] == "execute"
            assert cmd_read["command"] == "whatsapp_read"
            bridge_ws.send_json({
                "type": "action_result",
                "request_id": cmd_read["request_id"],
                "ok": True,
                "blocked": False,
                "data": {
                    "chats": [
                        {"contact": "Aman", "last_message": "Bhai aaj meeting kitne baje hai?"}
                    ]
                },
            })
            read_reply = user_ws.receive_json()
            assert read_reply["requires_approval"] is False
            assert "Aman" in read_reply["text"]

            # 2. WhatsApp Reply -> creates PENDING approval, does NOT dispatch yet
            user_ws.send_json({
                "type": "message",
                "text": "Aman ko reply kar do ki main 15 minute mein call karta hoon",
            })
            approval_prompt = user_ws.receive_json()
            assert approval_prompt["requires_approval"] is True
            assert approval_prompt["status"] == "PENDING"
            action_id = approval_prompt["action_id"]

            # 3. Approve -> transitions PENDING -> APPROVED and dispatches whatsapp_send
            user_ws.send_json({"type": "message", "text": "haan bhej do"})
            cmd_send = bridge_ws.receive_json()
            assert cmd_send["type"] == "execute"
            assert cmd_send["command"] == "whatsapp_send"
            assert cmd_send["approval_verified"] is True
            assert cmd_send["approval_token"] == action_id
            assert cmd_send["params"]["contact_name"] == "Aman"
            assert "15 minute" in cmd_send["params"]["text"]

            bridge_ws.send_json({
                "type": "action_result",
                "request_id": cmd_send["request_id"],
                "ok": True,
                "blocked": False,
                "data": {"sent": True, "contact": "Aman"},
            })
            final_reply = user_ws.receive_json()
            assert final_reply["status"] == "APPROVED"
            assert final_reply["executed"] is True
            assert "executed" in final_reply["text"].lower()

            record = asyncio.run(get_pending_approval(db_file, action_id))
            assert record is not None
            assert record.status == ApprovalStatus.APPROVED
