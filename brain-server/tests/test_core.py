"""Core pytest suite for AetherOS Brain Server."""

import asyncio
from pathlib import Path
from unittest.mock import patch

import aiosqlite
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
    update_approval_status,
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
async def test_safety_gate_atomic_cas_and_session_scoped_approval(tmp_path: Path):
    """SafetyGate enforces atomic PENDING -> APPROVED transition and session ownership."""
    db_file = str(tmp_path / "gate.db")
    await init_db(db_file)
    gate = SafetyGate()

    pending = await gate.request_approval(
        db_path=db_file,
        session_id="sess-owner",
        action_type="WHATSAPP_SEND",
        target="Alice",
        payload={"message": "Hi Alice"},
        prompt_text="Approve sending WhatsApp message to Alice?",
    )
    assert pending.status == ApprovalStatus.PENDING
    assert await gate.verify_approved(db_file, pending.action_id) is False

    # Session-scoped verification blocks another session
    with pytest.raises(ValueError, match="Session mismatch"):
        await gate.resolve_approval(
            db_file,
            pending.action_id,
            approve=True,
            session_id="sess-attacker",
        )

    approved = await gate.resolve_approval(
        db_file,
        pending.action_id,
        approve=True,
        session_id="sess-owner",
    )
    assert approved.status == ApprovalStatus.APPROVED
    assert await gate.verify_approved(db_file, pending.action_id) is True

    # Atomic CAS prevents duplicate resolution
    with pytest.raises(ValueError, match="already 'APPROVED'"):
        await update_approval_status(db_file, pending.action_id, ApprovalStatus.REJECTED)


def test_websocket_disconnected_bridge_marks_approval_failed(isolated_client):
    """When Windows Bridge is disconnected, approval transitions to FAILED (not EXECUTED)."""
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

        # Bridge is disconnected -> must mark FAILED and executed=False
        ws.send_json({"type": "approve", "action_id": action_id})
        failed_reply = ws.receive_json()
        assert failed_reply["status"] == "FAILED"
        assert failed_reply["executed"] is False
        assert "not connected" in failed_reply["text"].lower()

        record_after = asyncio.run(get_pending_approval(db_file, action_id))
        assert record_after is not None
        assert record_after.status == ApprovalStatus.FAILED


def test_session_scoped_websocket_approval_rejected_for_other_session(isolated_client):
    """A different WebSocket session cannot approve another session's action_id."""
    client, db_file = isolated_client
    with client.websocket_connect("/ws") as ws_owner:
        _ = ws_owner.receive_json()
        ws_owner.send_json({"type": "message", "text": "Send a WhatsApp message to Bob saying hi"})
        prompt = ws_owner.receive_json()
        action_id = prompt["action_id"]

        with client.websocket_connect("/ws") as ws_other:
            _ = ws_other.receive_json()
            ws_other.send_json({"type": "approve", "action_id": action_id})
            err = ws_other.receive_json()
            assert err["type"] == "error"
            assert "session mismatch" in err["error"].lower()

        record = asyncio.run(get_pending_approval(db_file, action_id))
        assert record is not None
        assert record.status == ApprovalStatus.PENDING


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


def test_websocket_mid_task_clarification_and_hinglish_voice_approval(isolated_client):
    """Incomplete WhatsApp triggers clarification; Hinglish + 'haan bhej do' approves cleanly."""
    client, db_file = isolated_client
    with client.websocket_connect("/ws") as ws:
        conn_msg = ws.receive_json()
        session_id = conn_msg["session_id"]

        ws.send_json({"type": "message", "text": "WhatsApp par message bhej do"})
        clarify_1 = ws.receive_json()
        assert clarify_1["clarification_needed"] is True
        assert clarify_1["requires_approval"] is False
        assert asyncio.run(get_pending_clarification(db_file, session_id)) is not None

        ws.send_json({"type": "message", "text": "Rahul"})
        clarify_2 = ws.receive_json()
        assert clarify_2["clarification_needed"] is True

        ws.send_json({"type": "message", "text": "Meeting 5 baje hai"})
        approval_msg = ws.receive_json()
        assert approval_msg["clarification_needed"] is False
        assert approval_msg["requires_approval"] is True
        assert approval_msg["status"] == "PENDING"
        action_id = approval_msg["action_id"]
        assert asyncio.run(get_pending_clarification(db_file, session_id)) is None

        # Even if bridge is offline, voice confirmation "haan bhej do" resolves PENDING -> FAILED
        ws.send_json({"type": "message", "text": "haan bhej do"})
        resolved_msg = ws.receive_json()
        assert resolved_msg["status"] == "FAILED"
        assert resolved_msg["action_id"] == action_id


def test_hinglish_whatsapp_entity_parsing(isolated_client):
    """Hinglish phrasings extract recipient and message without clarification."""
    client, db_file = isolated_client
    with client.websocket_connect("/ws") as ws:
        _ = ws.receive_json()

        for text, expected_recipient, expected_snippet in (
            ("Aman ko WhatsApp pe message bhejo ki main late aaunga", "Aman", "late"),
            ("WhatsApp par Rahul ko likho ki meeting kal hogi", "Rahul", "kal"),
        ):
            ws.send_json({"type": "message", "text": text})
            msg = ws.receive_json()
            assert msg["requires_approval"] is True
            assert msg["clarification_needed"] is False
            rec = asyncio.run(get_pending_approval(db_file, msg["action_id"]))
            assert rec is not None
            assert rec.payload.get("recipient") == expected_recipient
            assert expected_snippet in rec.payload.get("message", "").lower()

            # Clean up pending approval via cancel
            ws.send_json({"type": "message", "text": "cancel"})
            _ = ws.receive_json()


def test_stt_accepts_both_file_and_audio_fields_and_reports_warning(isolated_client):
    """POST /api/stt/transcribe accepts both 'file' and 'audio' fields with disabled warning."""
    client, _ = isolated_client

    for field_name in ("file", "audio"):
        resp = client.post(
            "/api/stt/transcribe",
            files={field_name: ("recording.webm", b"fake-audio-bytes", "audio/webm")},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["engine"] == "faster-whisper-disabled"
        assert "Local Whisper is disabled" in data["warning"]


def test_end_to_end_bridge_whatsapp_read_send_and_ui_sequence(isolated_client):
    """End-to-end brain-server <-> /ws/bridge: read, approved send -> EXECUTED, and UI sequence."""
    client, db_file = isolated_client

    with client.websocket_connect("/ws/bridge") as bridge_ws:
        bridge_hello = bridge_ws.receive_json()
        assert bridge_hello["type"] == "bridge_connected"

        with client.websocket_connect("/ws") as user_ws:
            _ = user_ws.receive_json()

            # 1. Safe WhatsApp Read
            user_ws.send_json({
                "type": "message",
                "text": "WhatsApp par koi naya message aaya hai kya?",
            })
            cmd_read = bridge_ws.receive_json()
            assert cmd_read["command"] == "whatsapp_read"
            bridge_ws.send_json({
                "type": "action_result",
                "request_id": cmd_read["request_id"],
                "ok": True,
                "blocked": False,
                "data": {"chats": [{"contact": "Aman", "last_message": "Meeting time?"}]},
            })
            read_reply = user_ws.receive_json()
            assert "Aman" in read_reply["text"]

            # 2. Approved WhatsApp Send -> EXECUTED
            user_ws.send_json({
                "type": "message",
                "text": "Aman ko reply kar do ki main 15 minute mein call karta hoon",
            })
            approval_prompt = user_ws.receive_json()
            action_id = approval_prompt["action_id"]

            user_ws.send_json({"type": "message", "text": "haan bhej do"})
            cmd_send = bridge_ws.receive_json()
            assert cmd_send["command"] == "whatsapp_send"
            assert cmd_send["approval_verified"] is True
            assert cmd_send["approval_token"] == action_id
            bridge_ws.send_json({
                "type": "action_result",
                "request_id": cmd_send["request_id"],
                "ok": True,
                "blocked": False,
                "data": {"sent": True, "contact": "Aman"},
            })
            final_reply = user_ws.receive_json()
            assert final_reply["status"] == "EXECUTED"
            assert final_reply["executed"] is True

            record = asyncio.run(get_pending_approval(db_file, action_id))
            assert record is not None
            assert record.status == ApprovalStatus.EXECUTED

            # 3. Sequential UI flow: open_app -> focus_window -> type_text
            user_ws.send_json({
                "type": "message",
                "text": "Notepad kholo aur meeting notes likho",
            })
            ui_prompt = user_ws.receive_json()
            ui_action_id = ui_prompt["action_id"]

            user_ws.send_json({"type": "approve", "action_id": ui_action_id})
            cmd_open = bridge_ws.receive_json()
            assert cmd_open["command"] == "ui_action"
            assert cmd_open["params"]["action"] == "open_app"
            assert cmd_open["approval_token"] == ui_action_id
            bridge_ws.send_json({
                "type": "action_result",
                "request_id": cmd_open["request_id"],
                "ok": True,
                "data": {"opened": True},
            })

            cmd_focus = bridge_ws.receive_json()
            assert cmd_focus["params"]["action"] == "focus_window"
            bridge_ws.send_json({
                "type": "action_result",
                "request_id": cmd_focus["request_id"],
                "ok": True,
                "data": {"focused": True},
            })

            cmd_type = bridge_ws.receive_json()
            assert cmd_type["params"]["action"] == "type_text"
            assert cmd_type["approval_token"] == ui_action_id
            bridge_ws.send_json({
                "type": "action_result",
                "request_id": cmd_type["request_id"],
                "ok": True,
                "data": {"typed": True},
            })

            ui_final = user_ws.receive_json()
            assert ui_final["status"] == "EXECUTED"
            assert ui_final["executed"] is True


@pytest.mark.asyncio
async def test_sqlite_migration_adds_missing_columns(tmp_path: Path):
    """init_db safely migrates an older pending_approvals table missing session_id."""
    db_file = str(tmp_path / "legacy.db")
    conn = await aiosqlite.connect(db_file)
    await conn.execute(
        """
        CREATE TABLE pending_approvals (
            action_id TEXT PRIMARY KEY,
            action_type TEXT NOT NULL,
            target TEXT NOT NULL DEFAULT '',
            payload TEXT NOT NULL DEFAULT '{}',
            prompt_text TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'PENDING',
            created_at TEXT NOT NULL
        );
        """
    )
    await conn.commit()
    await conn.close()

    await init_db(db_file)

    conn = await aiosqlite.connect(db_file)
    async with conn.execute("PRAGMA table_info(pending_approvals);") as cur:
        cols = {row[1] for row in await cur.fetchall()}
    await conn.close()
    assert {"session_id", "updated_at", "risk_level"}.issubset(cols)
