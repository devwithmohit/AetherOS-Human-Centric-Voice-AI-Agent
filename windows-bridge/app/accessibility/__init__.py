"""Accessibility driver package with OS-aware factory."""

import sys

from app.accessibility.base import AccessibilityDriver, UIElement, WindowInfo
from app.accessibility.mock_driver import MockAccessibilityDriver


def get_accessibility_driver(use_mock: bool = False) -> AccessibilityDriver:
    """Return MockAccessibilityDriver on non-Windows/test hosts, else WinAccessibilityDriver."""
    if use_mock or sys.platform != "win32":
        return MockAccessibilityDriver()
    from app.accessibility.win_driver import WinAccessibilityDriver

    return WinAccessibilityDriver()


__all__ = [
    "AccessibilityDriver",
    "MockAccessibilityDriver",
    "UIElement",
    "WindowInfo",
    "get_accessibility_driver",
]
