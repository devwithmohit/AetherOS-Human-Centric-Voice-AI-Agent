"""Windows Accessibility & Playwright Bridge WebSocket and command dispatcher."""

import asyncio
import contextlib
from typing import Any
import uuid

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

router = APIRouter(tags=["bridge"])

BRIDGE_HEARTBEAT_INTERVAL_SECONDS = 10.0


class BridgeManager:
    """Tracks active Windows Bridge WebSocket connections and dispatches commands."""

    def __init__(self) -> None:
        self.active_connections: list[WebSocket] = []
        self.pending_requests: dict[str, asyncio.Future[dict[str, Any]]] = {}

    def is_connected(self) -> bool:
        return len(self.active_connections) > 0

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        self.active_connections.append(websocket)

    def disconnect(self, websocket: WebSocket) -> None:
        if websocket in self.active_connections:
            self.active_connections.remove(websocket)

    def resolve_result(self, payload: dict[str, Any]) -> None:
        """Resolve a pending command Future when action_result arrives from Windows."""
        request_id = str(payload.get("request_id", ""))
        future = self.pending_requests.get(request_id)
        if future is not None and not future.done():
            future.set_result(payload)

    async def dispatch_command(
        self,
        command: str,
        params: dict[str, Any] | None = None,
        *,
        approval_token: str | None = None,
        approval_verified: bool = False,
        timeout: float = 15.0,
    ) -> dict[str, Any]:
        """Dispatch an execution payload to the connected Windows Bridge and await result."""
        if not self.active_connections:
            return {
                "ok": False,
                "blocked": False,
                "bridge_connected": False,
                "error": "Windows Bridge is not connected.",
            }

        ws = self.active_connections[-1]
        request_id = uuid.uuid4().hex
        loop = asyncio.get_running_loop()
        future: asyncio.Future[dict[str, Any]] = loop.create_future()
        self.pending_requests[request_id] = future

        try:
            await ws.send_json({
                "type": "execute",
                "request_id": request_id,
                "command": command,
                "params": params or {},
                "approval_token": approval_token,
                "approval_verified": approval_verified,
            })
            result = await asyncio.wait_for(future, timeout=timeout)
            return result
        except asyncio.TimeoutError:
            return {
                "ok": False,
                "blocked": False,
                "bridge_connected": True,
                "error": f"Timed out waiting for Windows Bridge response ({command}).",
            }
        finally:
            self.pending_requests.pop(request_id, None)


bridge_manager = BridgeManager()


@router.get("/api/bridge/status")
async def bridge_status() -> dict[str, Any]:
    """Report current Windows Bridge connection status and capabilities."""
    return {
        "connected": bridge_manager.is_connected(),
        "clients": len(bridge_manager.active_connections),
        "capabilities": ["ui_automation", "playwright_whatsapp"],
    }


@router.websocket("/ws/bridge")
async def bridge_websocket(websocket: WebSocket) -> None:
    """WebSocket channel for the native Windows Accessibility & Playwright bridge."""
    await bridge_manager.connect(websocket)
    await websocket.send_json({"type": "bridge_connected", "status": "ready"})

    async def _heartbeat_loop() -> None:
        while True:
            await asyncio.sleep(BRIDGE_HEARTBEAT_INTERVAL_SECONDS)
            await websocket.send_json({"type": "ping"})

    heartbeat_task = asyncio.create_task(_heartbeat_loop())
    try:
        while True:
            data = await websocket.receive_json()
            msg_type = data.get("type")
            if msg_type == "ping":
                await websocket.send_json({"type": "pong"})
            elif msg_type == "pong":
                continue
            elif msg_type == "action_result":
                bridge_manager.resolve_result(data)
            else:
                await websocket.send_json({"type": "ack", "received_type": msg_type})
    except (WebSocketDisconnect, Exception):
        pass
    finally:
        heartbeat_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await heartbeat_task
        bridge_manager.disconnect(websocket)
