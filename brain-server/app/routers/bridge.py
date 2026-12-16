"""Windows Accessibility & Playwright Bridge WebSocket and status endpoints."""

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

router = APIRouter(tags=["bridge"])


class BridgeManager:
    """Tracks active native Windows Bridge WebSocket connections."""

    def __init__(self) -> None:
        self.active_connections: list[WebSocket] = []

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        self.active_connections.append(websocket)

    def disconnect(self, websocket: WebSocket) -> None:
        if websocket in self.active_connections:
            self.active_connections.remove(websocket)


bridge_manager = BridgeManager()


@router.get("/api/bridge/status")
async def bridge_status() -> dict:
    """Report current Windows Bridge connection status and capabilities."""
    return {
        "connected": len(bridge_manager.active_connections) > 0,
        "clients": len(bridge_manager.active_connections),
        "capabilities": ["ui_automation", "playwright_whatsapp"],
    }


@router.websocket("/ws/bridge")
async def bridge_websocket(websocket: WebSocket) -> None:
    """WebSocket channel for the native Windows Accessibility & Playwright bridge."""
    await bridge_manager.connect(websocket)
    await websocket.send_json({"type": "bridge_connected", "status": "ready"})
    try:
        while True:
            data = await websocket.receive_json()
            msg_type = data.get("type")
            if msg_type == "ping":
                await websocket.send_json({"type": "pong"})
            else:
                await websocket.send_json({"type": "ack", "received_type": msg_type})
    except WebSocketDisconnect:
        bridge_manager.disconnect(websocket)
