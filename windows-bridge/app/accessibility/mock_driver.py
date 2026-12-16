"""Deterministic mock accessibility driver for Linux/WSL2 CI and pytest."""

from typing import Any

from app.accessibility.base import AccessibilityDriver, UIElement, WindowInfo


class MockAccessibilityDriver(AccessibilityDriver):
    """In-memory desktop UI state for cross-platform verification."""

    def __init__(self) -> None:
        self.windows: list[WindowInfo] = [
            WindowInfo(title="Untitled - Notepad", process_name="notepad.exe", handle=101),
            WindowInfo(title="WhatsApp - Google Chrome", process_name="chrome.exe", handle=202),
        ]
        self.focused_window: str = "Untitled - Notepad"
        self.typed_history: list[str] = []
        self.clicked_elements: list[str] = []

    async def list_windows(self) -> list[WindowInfo]:
        return list(self.windows)

    async def focus_window(self, title_query: str) -> dict[str, Any]:
        for win in self.windows:
            if title_query.lower() in win.title.lower():
                self.focused_window = win.title
                return {"focused": True, "title": win.title}
        return {"focused": False, "error": f"No window matching '{title_query}' found."}

    async def inspect_elements(
        self,
        window_title: str | None = None,
        limit: int = 30,
    ) -> list[UIElement]:
        elements = [
            UIElement(name="Text Editor", control_type="EditControl", automation_id="editor-1"),
            UIElement(name="Save", control_type="ButtonControl", automation_id="btn-save"),
            UIElement(name="File", control_type="MenuItemControl", automation_id="menu-file"),
        ]
        return elements[:limit]

    async def click_element(
        self,
        name: str | None = None,
        automation_id: str | None = None,
        window_title: str | None = None,
    ) -> dict[str, Any]:
        target = name or automation_id or "unknown"
        self.clicked_elements.append(target)
        return {"clicked": True, "target": target, "window": window_title or self.focused_window}

    async def type_text(
        self,
        text: str,
        window_title: str | None = None,
    ) -> dict[str, Any]:
        if window_title:
            await self.focus_window(window_title)
        self.typed_history.append(text)
        return {"typed": True, "length": len(text), "window": self.focused_window}

    async def open_app(self, app_name: str) -> dict[str, Any]:
        normalized = app_name.strip().lower()
        title_map = {
            "notepad": "Untitled - Notepad",
            "chrome": "New Tab - Google Chrome",
            "calculator": "Calculator",
            "code": "Visual Studio Code",
            "vscode": "Visual Studio Code",
            "explorer": "File Explorer",
            "spotify": "Spotify",
        }
        title = title_map.get(normalized, normalized.title())
        if not any(w.title == title for w in self.windows):
            self.windows.append(
                WindowInfo(title=title, process_name=f"{normalized}.exe", handle=len(self.windows) + 100)
            )
        self.focused_window = title
        return {"opened": True, "app_name": normalized, "title": title}
