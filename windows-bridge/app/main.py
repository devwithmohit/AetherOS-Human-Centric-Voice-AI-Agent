"""WebSocket bridge client connecting Windows host to brain-server /ws/bridge."""

import asyncio
import json
import logging
from typing import Any

import websockets

from app.accessibility import AccessibilityDriver, get_accessibility_driver
from app.config import Settings, get_settings
from app.policy_guard import PolicyGuard
from app.whatsapp.playwright_bot import WhatsAppBot

logger = logging.getLogger("windows-bridge")


class BridgeClient:
    """Dispatches brain-server commands to Windows Accessibility & WhatsApp Bot."""

    def __init__(
        self,
        settings: Settings | None = None,
        driver: AccessibilityDriver | None = None,
        whatsapp_bot: WhatsAppBot | None = None,
        policy_guard: PolicyGuard | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.policy_guard = policy_guard or PolicyGuard(allowed_apps=set(self.settings.ALLOWED_APPS))
        self.driver = driver or get_accessibility_driver(use_mock=self.settings.USE_MOCK_DRIVER)
        self.whatsapp_bot = whatsapp_bot or WhatsAppBot(
            profile_dir=self.settings.WHATSAPP_PROFILE_DIR,
            policy_guard=self.policy_guard,
        )

    async def handle_command(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Execute a single command from brain-server and return a structured action_result."""
        request_id = payload.get("request_id", "")
        command = str(payload.get("command", "")).strip().lower()
        params: dict[str, Any] = payload.get("params") or {}
        approval_token = payload.get("approval_token") or params.get("approval_token")

        try:
            if command == "whatsapp_read":
                contact = params.get("contact_name")
                limit = int(params.get("limit", 10))
                if contact:
                    data = await self.whatsapp_bot.read_chat_messages(contact, limit=limit)
                else:
                    data = await self.whatsapp_bot.read_unread_chats(limit=limit)
                return {
                    "type": "action_result",
                    "request_id": request_id,
                    "ok": True,
                    "blocked": False,
                    "data": {"chats": data},
                }

            if command == "whatsapp_send":
                contact = str(params.get("contact_name", ""))
                text = str(params.get("text", ""))
                approval_verified = bool(payload.get("approval_verified", False))
                result = await self.whatsapp_bot.send_whatsapp_message(
                    contact_name=contact,
                    text=text,
                    approval_token=approval_token,
                    approval_verified=approval_verified,
                )
                return {
                    "type": "action_result",
                    "request_id": request_id,
                    "ok": True,
                    "blocked": False,
                    "data": result,
                }

            if command == "ui_action":
                action = str(params.get("action", "")).strip().lower()
                action_params = params.get("args") or params
                decision = self.policy_guard.validate_ui_action(
                    action,
                    action_params,
                    approval_token=approval_token,
                )
                if not decision.allowed:
                    return {
                        "type": "action_result",
                        "request_id": request_id,
                        "ok": False,
                        "blocked": True,
                        "error": decision.reason,
                    }
                data = await self._execute_ui_action(action, action_params)
                action_ok = True
                if isinstance(data, dict):
                    if data.get("opened") is False or data.get("typed") is False or data.get("focused") is False:
                        action_ok = False
                return {
                    "type": "action_result",
                    "request_id": request_id,
                    "ok": action_ok,
                    "blocked": False,
                    "data": data,
                    "error": data.get("error") if isinstance(data, dict) and not action_ok else None,
                }

            return {
                "type": "action_result",
                "request_id": request_id,
                "ok": False,
                "blocked": False,
                "error": f"Unknown bridge command: '{command}'.",
            }
        except PermissionError as exc:
            return {
                "type": "action_result",
                "request_id": request_id,
                "ok": False,
                "blocked": True,
                "error": str(exc),
            }
        except Exception as exc:
            return {
                "type": "action_result",
                "request_id": request_id,
                "ok": False,
                "blocked": False,
                "error": str(exc),
            }

    async def _execute_ui_action(self, action: str, args: dict[str, Any]) -> Any:
        if action == "list_windows":
            return [w.model_dump() for w in await self.driver.list_windows()]
        if action == "focus_window":
            return await self.driver.focus_window(str(args.get("title_query", "")))
        if action == "inspect_elements":
            elements = await self.driver.inspect_elements(
                window_title=args.get("window_title"),
                limit=int(args.get("limit", 30)),
            )
            return [e.model_dump() for e in elements]
        if action == "click_element":
            return await self.driver.click_element(
                name=args.get("name"),
                automation_id=args.get("automation_id"),
                window_title=args.get("window_title"),
            )
        if action == "type_text":
            return await self.driver.type_text(
                text=str(args.get("text", "")),
                window_title=args.get("window_title"),
            )
        if action == "open_app":
            return await self.driver.open_app(str(args.get("app_name", "")))
        raise ValueError(f"Unsupported UI action: {action}")

    async def process_ws_message(self, ws: Any, raw: str) -> None:
        """Process a single incoming WebSocket JSON frame."""
        msg = json.loads(raw)
        msg_type = msg.get("type")
        if msg_type == "ping":
            await ws.send(json.dumps({"type": "pong"}))
            return
        if msg_type == "pong":
            return
        if msg_type == "execute":
            result = await self.handle_command(msg)
            await ws.send(json.dumps(result))

    async def run_forever(self) -> None:
        """Maintain persistent outbound WebSocket connection to brain-server."""
        while True:
            try:
                async with websockets.connect(self.settings.BRAIN_WS_URL) as ws:
                    logger.info("Connected to brain-server at %s", self.settings.BRAIN_WS_URL)
                    while True:
                        try:
                            raw = await asyncio.wait_for(
                                ws.recv(),
                                timeout=self.settings.HEARTBEAT_INTERVAL_SECONDS,
                            )
                        except asyncio.TimeoutError:
                            # Idle connection: send lightweight client ping instead of dropping socket
                            await ws.send(json.dumps({"type": "ping"}))
                            continue
                        await self.process_ws_message(ws, raw)
            except Exception as exc:
                logger.warning("Bridge connection error (%s); reconnecting...", exc)
                await asyncio.sleep(self.settings.RECONNECT_DELAY_SECONDS)


if __name__ == "__main__":  # pragma: no cover
    logging.basicConfig(level=logging.INFO)
    asyncio.run(BridgeClient().run_forever())
