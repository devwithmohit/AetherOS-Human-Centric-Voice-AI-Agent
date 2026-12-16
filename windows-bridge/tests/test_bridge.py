"""Comprehensive pytest suite for windows-bridge (runs cleanly on Ubuntu WSL2)."""

import pytest

from app.accessibility.mock_driver import MockAccessibilityDriver
from app.config import Settings
from app.main import BridgeClient
from app.policy_guard import PolicyGuard
from app.whatsapp.playwright_bot import MockWhatsAppBackend, WhatsAppBot


def test_policy_guard_blocks_windows_settings_and_admin_tools():
    """PolicyGuard strictly blocks ms-settings:, regedit, powershell, cmd, and system paths."""
    guard = PolicyGuard()

    blocked_cases = [
        ("open_app", {"app_name": "regedit"}),
        ("open_app", {"app_name": "powershell.exe"}),
        ("open_app", {"app_name": "cmd.exe"}),
        ("open_app", {"app_name": "taskmgr"}),
        ("open_app", {"app_name": "control.exe"}),
        ("type_text", {"text": "ms-settings:windowsupdate"}),
        ("type_text", {"text": "C:\\Windows\\System32\\cmd.exe"}),
        ("click_element", {"name": "HKEY_LOCAL_MACHINE\\SOFTWARE"}),
        ("focus_window", {"title_query": "Control Panel"}),
    ]

    for action, params in blocked_cases:
        decision = guard.validate_ui_action(action, params)
        assert decision.allowed is False, f"Expected BLOCK for {action} {params}"


def test_policy_guard_allows_safe_user_apps_and_ui_actions():
    """PolicyGuard permits safe user apps and UI automation actions."""
    guard = PolicyGuard()

    for app_name in ("chrome", "notepad", "calculator", "code", "explorer", "spotify"):
        decision = guard.validate_ui_action("open_app", {"app_name": app_name})
        assert decision.allowed is True, f"Expected ALLOW for {app_name}"

    for action, params in (
        ("list_windows", {}),
        ("focus_window", {"title_query": "Notepad"}),
        ("inspect_elements", {"window_title": "Notepad"}),
        ("click_element", {"name": "Save"}),
        ("type_text", {"text": "Meeting notes at 5 PM"}),
    ):
        decision = guard.validate_ui_action(action, params)
        assert decision.allowed is True, f"Expected ALLOW for {action}"


@pytest.mark.asyncio
async def test_whatsapp_bot_read_works_and_send_requires_verified_approval():
    """WhatsApp read/draft work without approval; send refuses unless approval_verified=True."""
    backend = MockWhatsAppBackend()
    bot = WhatsAppBot(backend=backend)

    unread = await bot.read_unread_chats()
    assert len(unread) == 2
    assert unread[0]["contact"] == "Aman"

    msgs = await bot.read_chat_messages("Aman")
    assert len(msgs) == 1
    assert "meeting" in msgs[0]["text"].lower()

    preview = bot.draft_reply_preview("Aman", "I will call in 15 mins")
    assert preview["requires_approval"] is True

    with pytest.raises(PermissionError, match="verified approval_token"):
        await bot.send_whatsapp_message("Aman", "Hello", approval_token=None, approval_verified=False)

    with pytest.raises(PermissionError, match="verified approval_token"):
        await bot.send_whatsapp_message("Aman", "Hello", approval_token="tok-123", approval_verified=False)

    sent = await bot.send_whatsapp_message(
        "Aman",
        "Main 15 minute mein call karta hoon",
        approval_token="action-123",
        approval_verified=True,
    )
    assert sent["sent"] is True
    assert len(backend.sent_messages) == 1


@pytest.mark.asyncio
async def test_bridge_client_command_dispatch():
    """BridgeClient dispatches safe UI/WhatsApp reads and enforces approval on sends."""
    driver = MockAccessibilityDriver()
    backend = MockWhatsAppBackend()
    bot = WhatsAppBot(backend=backend)
    client = BridgeClient(
        settings=Settings(USE_MOCK_DRIVER=True),
        driver=driver,
        whatsapp_bot=bot,
    )

    # 1. Safe whatsapp_read
    read_res = await client.handle_command({
        "type": "execute",
        "request_id": "req-1",
        "command": "whatsapp_read",
        "params": {"limit": 5},
    })
    assert read_res["ok"] is True
    assert len(read_res["data"]["chats"]) == 2

    # 2. Unapproved whatsapp_send -> blocked
    unapproved_res = await client.handle_command({
        "type": "execute",
        "request_id": "req-2",
        "command": "whatsapp_send",
        "params": {"contact_name": "Aman", "text": "Hi"},
        "approval_verified": False,
    })
    assert unapproved_res["ok"] is False
    assert unapproved_res["blocked"] is True

    # 3. Approved whatsapp_send -> ok
    approved_res = await client.handle_command({
        "type": "execute",
        "request_id": "req-3",
        "command": "whatsapp_send",
        "params": {"contact_name": "Aman", "text": "Hi"},
        "approval_token": "act-999",
        "approval_verified": True,
    })
    assert approved_res["ok"] is True
    assert approved_res["data"]["sent"] is True

    # 4. Safe UI action: open_app + type_text
    open_res = await client.handle_command({
        "type": "execute",
        "request_id": "req-4",
        "command": "ui_action",
        "params": {"action": "open_app", "app_name": "notepad"},
    })
    assert open_res["ok"] is True

    type_res = await client.handle_command({
        "type": "execute",
        "request_id": "req-5",
        "command": "ui_action",
        "params": {"action": "type_text", "text": "Meeting notes"},
    })
    assert type_res["ok"] is True
    assert "Meeting notes" in driver.typed_history

    # 5. Blocked UI action: regedit
    blocked_ui = await client.handle_command({
        "type": "execute",
        "request_id": "req-6",
        "command": "ui_action",
        "params": {"action": "open_app", "app_name": "regedit"},
    })
    assert blocked_ui["ok"] is False
    assert blocked_ui["blocked"] is True
