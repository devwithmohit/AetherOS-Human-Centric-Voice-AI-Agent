"""Comprehensive pytest suite for windows-bridge (runs cleanly on Ubuntu WSL2)."""

import json
import pytest

from app.accessibility.mock_driver import MockAccessibilityDriver
from app.config import Settings
from app.main import BridgeClient
from app.policy_guard import PolicyGuard
from app.whatsapp.playwright_bot import MockWhatsAppBackend, WhatsAppBot


class _FakeWebSocket:
    def __init__(self) -> None:
        self.sent: list[dict] = []

    async def send(self, data: str) -> None:
        self.sent.append(json.loads(data))


def test_policy_guard_blocks_windows_settings_and_admin_tools():
    """PolicyGuard strictly blocks ms-settings:, regedit, powershell, cmd, and system paths."""
    guard = PolicyGuard()

    blocked_cases = [
        ("open_app", {"app_name": "regedit"}, "tok-1"),
        ("open_app", {"app_name": "powershell.exe"}, "tok-1"),
        ("open_app", {"app_name": "cmd.exe"}, "tok-1"),
        ("open_app", {"app_name": "taskmgr"}, "tok-1"),
        ("open_app", {"app_name": "control.exe"}, "tok-1"),
        ("type_text", {"text": "ms-settings:windowsupdate"}, "tok-1"),
        ("type_text", {"text": "C:\\Windows\\System32\\cmd.exe"}, "tok-1"),
        ("click_element", {"name": "HKEY_LOCAL_MACHINE\\SOFTWARE"}, "tok-1"),
        ("focus_window", {"title_query": "Control Panel"}, None),
    ]

    for action, params, token in blocked_cases:
        decision = guard.validate_ui_action(action, params, approval_token=token)
        assert decision.allowed is False, f"Expected BLOCK for {action} {params}"


def test_policy_guard_enforces_token_on_mutating_actions_only():
    """Mutating UI actions require approval_token; read-only inspection does not."""
    guard = PolicyGuard()

    # Read-only actions allowed without approval_token
    for action, params in (
        ("list_windows", {}),
        ("focus_window", {"title_query": "Notepad"}),
        ("inspect_elements", {"window_title": "Notepad"}),
    ):
        assert guard.validate_ui_action(action, params, approval_token=None).allowed is True

    # Mutating actions rejected without approval_token
    for action, params in (
        ("open_app", {"app_name": "notepad"}),
        ("click_element", {"name": "Save"}),
        ("type_text", {"text": "Meeting notes at 5 PM"}),
    ):
        no_tok = guard.validate_ui_action(action, params, approval_token=None)
        assert no_tok.allowed is False
        assert "approval_token" in no_tok.reason

        with_tok = guard.validate_ui_action(action, params, approval_token="action-123")
        assert with_tok.allowed is True


@pytest.mark.asyncio
async def test_whatsapp_bot_unread_filtering_header_check_and_qr_guard():
    """WhatsApp read filters strictly for unread badges, checks login, and verifies header."""
    backend = MockWhatsAppBackend(logged_in=True)
    bot = WhatsAppBot(backend=backend)

    # AlreadyReadChat (unread_count=0) must be filtered out
    unread = await bot.read_unread_chats()
    assert len(unread) == 2
    assert all(int(c["unread_count"]) > 0 for c in unread)

    # When no unread chats exist, returns []
    for c in backend.chats:
        c["unread_count"] = 0
    assert await bot.read_unread_chats() == []

    # Contact header mismatch rejected
    with pytest.raises(ValueError, match="header mismatch"):
        await bot.send_whatsapp_message(
            "UnknownPerson",
            "Hello",
            approval_token="tok-1",
            approval_verified=True,
        )

    # QR login required error when logged_out
    logged_out_bot = WhatsAppBot(backend=MockWhatsAppBackend(logged_in=False))
    with pytest.raises(RuntimeError, match="QR login required"):
        await logged_out_bot.read_unread_chats()


@pytest.mark.asyncio
async def test_bridge_client_command_dispatch_and_ping_pong():
    """BridgeClient enforces approval_token on mutating UI actions and responds to ping."""
    driver = MockAccessibilityDriver()
    backend = MockWhatsAppBackend()
    bot = WhatsAppBot(backend=backend)
    client = BridgeClient(
        settings=Settings(USE_MOCK_DRIVER=True),
        driver=driver,
        whatsapp_bot=bot,
    )

    # 1. Heartbeat ping -> pong
    fake_ws = _FakeWebSocket()
    await client.process_ws_message(fake_ws, json.dumps({"type": "ping"}))
    assert fake_ws.sent == [{"type": "pong"}]

    # 2. Mutating ui_action without approval_token -> blocked
    unapproved_ui = await client.handle_command({
        "type": "execute",
        "request_id": "req-ui-1",
        "command": "ui_action",
        "params": {"action": "type_text", "text": "Should be blocked"},
    })
    assert unapproved_ui["ok"] is False
    assert unapproved_ui["blocked"] is True

    # 3. Read-only ui_action without approval_token -> allowed
    list_res = await client.handle_command({
        "type": "execute",
        "request_id": "req-ui-2",
        "command": "ui_action",
        "params": {"action": "list_windows"},
    })
    assert list_res["ok"] is True
    assert len(list_res["data"]) >= 1

    # 4. Mutating ui_action with approval_token -> ok
    open_res = await client.handle_command({
        "type": "execute",
        "request_id": "req-ui-3",
        "command": "ui_action",
        "params": {"action": "open_app", "app_name": "notepad"},
        "approval_token": "act-123",
    })
    assert open_res["ok"] is True

    type_res = await client.handle_command({
        "type": "execute",
        "request_id": "req-ui-4",
        "command": "ui_action",
        "params": {"action": "type_text", "text": "Meeting notes", "window_title": "Notepad"},
        "approval_token": "act-123",
    })
    assert type_res["ok"] is True
    assert "Meeting notes" in driver.typed_history

    # 5. Focus failure propagates ok=False
    bad_focus = await client.handle_command({
        "type": "execute",
        "request_id": "req-ui-5",
        "command": "ui_action",
        "params": {"action": "focus_window", "title_query": "NonExistentWindowXYZ"},
    })
    assert bad_focus["ok"] is False
