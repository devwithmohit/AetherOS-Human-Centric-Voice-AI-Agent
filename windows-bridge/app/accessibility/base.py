"""Abstract AccessibilityDriver interface and schemas."""

from abc import ABC, abstractmethod
from typing import Any

from pydantic import BaseModel


class WindowInfo(BaseModel):
    """Metadata describing an open desktop window."""

    title: str
    process_name: str = ""
    handle: int = 0


class UIElement(BaseModel):
    """Accessible UI element metadata."""

    name: str
    control_type: str
    automation_id: str = ""
    is_enabled: bool = True


class AccessibilityDriver(ABC):
    """Platform-independent interface for safe desktop UI automation."""

    @abstractmethod
    async def list_windows(self) -> list[WindowInfo]:
        """Return currently open top-level user windows."""

    @abstractmethod
    async def focus_window(self, title_query: str) -> dict[str, Any]:
        """Bring a matching window to the foreground."""

    @abstractmethod
    async def inspect_elements(
        self,
        window_title: str | None = None,
        limit: int = 30,
    ) -> list[UIElement]:
        """Inspect accessible buttons, inputs, and menu items in a window."""

    @abstractmethod
    async def click_element(
        self,
        name: str | None = None,
        automation_id: str | None = None,
        window_title: str | None = None,
    ) -> dict[str, Any]:
        """Invoke or click a matching UI element."""

    @abstractmethod
    async def type_text(
        self,
        text: str,
        window_title: str | None = None,
    ) -> dict[str, Any]:
        """Type text into the focused window/control."""

    @abstractmethod
    async def open_app(self, app_name: str) -> dict[str, Any]:
        """Launch an allowed user application."""
