"""Core pytest suite for AetherOS Brain Server."""

from pathlib import Path

from fastapi.testclient import TestClient
import pytest

from app.config import Settings
from app.database import init_db
from app.main import app
from app.models import ApprovalStatus, get_chat_history, get_pending_approval
from app.safety_gate import Decision, SafetyGate


@pytest.fixture
def isolated_client(tmp_path: Path):
    """Provide a TestClient backed by a fresh temporary SQLite database."""
    db_file = str(tmp_path / "test_brain.db")
    test_settings = Settings(
        SQLITE_DB_PATH=db_file,
        GEMINI_API_KEY="",
    )
    app.state.settings = test_settings
    app.state.db_path = db_file

    import asyncio

    asyncio.run(init_db(db_file))
    with TestClient(app) as client:
        # Override lifespan-initialized state with test_settings / db_file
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
    import asyncio

    client, db_file = isolated_client
    with client.websocket_connect("/ws") as ws:
        conn_msg = ws.receive_json()
        assert conn_msg["type"] == "connection"
        assert conn_msg["status"] == "connected"
        session_id = conn_msg["session_id"]

        ws.send_json({"type": "message", "text": "Hello AetherOS, what can you do?"})
        reply = ws.receive_json()
        assert reply["type"] == "response"
        assert reply["requires_approval"] is False
        assert reply["blocked"] is False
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
    import asyncio

    client, db_file = isolated_client
    with client.websocket_connect("/ws") as ws:
        _ = ws.receive_json()

        # 1. Blocked Windows settings attempt
        ws.send_json({"type": "message", "text": "Open regedit and modify Windows registry"})
        blocked_reply = ws.receive_json()
        assert blocked_reply["blocked"] is True
        assert blocked_reply["requires_approval"] is False

        # 2. Sensitive WhatsApp action -> requires approval
        ws.send_json({"type": "message", "text": "Send a WhatsApp message to Bob saying hello"})
        approval_prompt = ws.receive_json()
        assert approval_prompt["requires_approval"] is True
        assert approval_prompt["status"] == "PENDING"
        action_id = approval_prompt["action_id"]

        record_before = asyncio.run(get_pending_approval(db_file, action_id))
        assert record_before is not None
        assert record_before.status == ApprovalStatus.PENDING

        # 3. Approve via WebSocket
        ws.send_json({"type": "approve", "action_id": action_id})
        approved_reply = ws.receive_json()
        assert approved_reply["status"] == "APPROVED"
        assert approved_reply["executed"] is True

        record_after = asyncio.run(get_pending_approval(db_file, action_id))
        assert record_after is not None
        assert record_after.status == ApprovalStatus.APPROVED


def test_voice_and_bridge_endpoints(isolated_client):
    """Voice stub endpoints and bridge status endpoint respond cleanly."""
    client, _ = isolated_client

    stt_resp = client.post(
        "/api/stt/transcribe",
        files={"file": ("recording.webm", b"fake-audio-bytes", "audio/webm")},
    )
    assert stt_resp.status_code == 200
    assert stt_resp.json()["bytes_received"] == len(b"fake-audio-bytes")

    tts_resp = client.post(
        "/api/tts/synthesize",
        json={"text": "Hello world", "voice": "en-US-AriaNeural"},
    )
    assert tts_resp.status_code == 200
    assert tts_resp.json()["text"] == "Hello world"

    bridge_resp = client.get("/api/bridge/status")
    assert bridge_resp.status_code == 200
    assert bridge_resp.json()["connected"] is False
