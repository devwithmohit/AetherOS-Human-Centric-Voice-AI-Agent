"""Real Windows UIAutomation driver (runs only on win32)."""

import asyncio
import subprocess
import sys
import time
from typing import Any

from app.accessibility.base import AccessibilityDriver, UIElement, WindowInfo

if sys.platform == "win32":  # pragma: no cover
    import uiautomation as auto  # type: ignore[import-not-found]
else:
    auto = None


_APP_LAUNCH_COMMANDS: dict[str, list[str]] = {
    "notepad": ["notepad.exe"],
    "calculator": ["calc.exe"],
    "explorer": ["explorer.exe"],
    "chrome": ["cmd", "/c", "start", "chrome"],
    "code": ["cmd", "/c", "start", "code"],
    "vscode": ["cmd", "/c", "start", "code"],
    "spotify": ["cmd", "/c", "start", "spotify:"],
}

_APP_WINDOW_TITLE_HINTS: dict[str, str] = {
    "notepad": "Notepad",
    "calculator": "Calculator",
    "explorer": "File Explorer",
    "chrome": "Chrome",
    "code": "Visual Studio Code",
    "vscode": "Visual Studio Code",
    "spotify": "Spotify",
}

_DESKTOP_WINDOW_TITLES: frozenset[str] = frozenset({
    "",
    "program manager",
    "desktop",
    "taskbar",
})


class WinAccessibilityDriver(AccessibilityDriver):
    """Native Windows UIAutomation driver backed by `uiautomation`."""

    def _require_windows(self) -> None:
        if auto is None or sys.platform != "win32":
            raise RuntimeError("WinAccessibilityDriver requires Windows (win32) with uiautomation installed.")

    async def list_windows(self) -> list[WindowInfo]:
        self._require_windows()

        def _list() -> list[WindowInfo]:
            root = auto.GetRootControl()
            results: list[WindowInfo] = []
            for win in root.GetChildren():
                name = (win.Name or "").strip()
                if name:
                    results.append(
                        WindowInfo(
                            title=name,
                            process_name=str(getattr(win, "ClassName", "") or ""),
                            handle=int(getattr(win, "NativeWindowHandle", 0) or 0),
                        )
                    )
            return results

        return await asyncio.to_thread(_list)

    async def focus_window(self, title_query: str) -> dict[str, Any]:
        self._require_windows()

        def _focus() -> dict[str, Any]:
            win = auto.WindowControl(searchDepth=1, SubName=title_query)
            if not win.Exists(1, 0.2):
                return {"focused": False, "error": f"Window '{title_query}' not found."}
            win.SetFocus()
            fg = auto.GetForegroundWindow()
            fg_name = (getattr(fg, "Name", "") or "").strip()
            if title_query.lower() not in fg_name.lower() and fg_name.lower() in _DESKTOP_WINDOW_TITLES:
                return {"focused": False, "error": f"Window '{title_query}' did not acquire foreground focus."}
            return {"focused": True, "title": win.Name}

        return await asyncio.to_thread(_focus)

    async def inspect_elements(
        self,
        window_title: str | None = None,
        limit: int = 30,
    ) -> list[UIElement]:
        self._require_windows()

        def _inspect() -> list[UIElement]:
            target = (
                auto.WindowControl(searchDepth=1, SubName=window_title)
                if window_title
                else auto.GetForegroundWindow()
            )
            if not target or not target.Exists(1, 0.2):
                return []
            elements: list[UIElement] = []
            for ctrl, _depth in auto.WalkControl(target, maxDepth=4):
                if len(elements) >= limit:
                    break
                ctype = getattr(ctrl, "ControlTypeName", "")
                if ctype in {"ButtonControl", "EditControl", "MenuItemControl", "DocumentControl"}:
                    elements.append(
                        UIElement(
                            name=ctrl.Name or "",
                            control_type=ctype,
                            automation_id=getattr(ctrl, "AutomationId", "") or "",
                            is_enabled=bool(getattr(ctrl, "IsEnabled", True)),
                        )
                    )
            return elements

        return await asyncio.to_thread(_inspect)

    async def click_element(
        self,
        name: str | None = None,
        automation_id: str | None = None,
        window_title: str | None = None,
    ) -> dict[str, Any]:
        self._require_windows()

        def _click() -> dict[str, Any]:
            root = (
                auto.WindowControl(searchDepth=1, SubName=window_title)
                if window_title
                else auto.GetForegroundWindow()
            )
            kwargs: dict[str, Any] = {}
            if name:
                kwargs["Name"] = name
            if automation_id:
                kwargs["AutomationId"] = automation_id
            ctrl = root.Control(**kwargs)
            if not ctrl.Exists(1, 0.2):
                return {"clicked": False, "error": "Target element not found."}
            ctrl.Click()
            return {"clicked": True, "target": name or automation_id}

        return await asyncio.to_thread(_click)

    async def type_text(
        self,
        text: str,
        window_title: str | None = None,
    ) -> dict[str, Any]:
        self._require_windows()

        def _type() -> dict[str, Any]:
            if window_title:
                win = auto.WindowControl(searchDepth=1, SubName=window_title)
                if not win.Exists(1, 0.2):
                    return {"typed": False, "error": f"Target window '{window_title}' not found."}
                win.SetFocus()

            fg = auto.GetForegroundWindow()
            fg_name = (getattr(fg, "Name", "") or "").strip()
            if fg is None or fg_name.lower() in _DESKTOP_WINDOW_TITLES:
                return {"typed": False, "error": "Refused to type: no active non-desktop foreground window."}
            if window_title and window_title.lower() not in fg_name.lower():
                return {
                    "typed": False,
                    "error": f"Foreground window '{fg_name}' does not match '{window_title}'.",
                }

            auto.SendKeys(text)
            return {"typed": True, "length": len(text), "window": fg_name}

        return await asyncio.to_thread(_type)

    async def open_app(self, app_name: str) -> dict[str, Any]:
        self._require_windows()
        normalized = app_name.strip().lower()
        cmd = _APP_LAUNCH_COMMANDS.get(normalized)
        if not cmd:
            return {"opened": False, "error": f"Unknown app '{app_name}'."}

        def _launch_and_wait() -> dict[str, Any]:
            subprocess.Popen(cmd)
            title_hint = _APP_WINDOW_TITLE_HINTS.get(normalized, normalized)
            deadline = time.monotonic() + 5.0
            while time.monotonic() < deadline:
                win = auto.WindowControl(searchDepth=1, SubName=title_hint)
                if win.Exists(0.2, 0.1):
                    win.SetFocus()
                    return {"opened": True, "app_name": normalized, "title": win.Name}
                time.sleep(0.2)
            return {
                "opened": False,
                "app_name": normalized,
                "error": f"Timed out waiting for '{title_hint}' window to appear and focus.",
            }

        return await asyncio.to_thread(_launch_and_wait)
