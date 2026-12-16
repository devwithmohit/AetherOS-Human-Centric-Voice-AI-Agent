"""Strict Windows safety boundary for windows-bridge.

Blocks any action targeting Windows Settings (ms-settings:), Control Panel,
Registry, Task Manager, shells/terminals, admin elevation, or system paths,
and enforces HITL approval tokens on state-mutating UI actions.
"""

from dataclasses import dataclass
import re
from typing import Any


READ_ONLY_UI_ACTIONS: frozenset[str] = frozenset({
    "list_windows",
    "focus_window",
    "inspect_elements",
})

MUTATING_UI_ACTIONS: frozenset[str] = frozenset({
    "click_element",
    "type_text",
    "open_app",
})

SAFE_UI_ACTIONS: frozenset[str] = READ_ONLY_UI_ACTIONS | MUTATING_UI_ACTIONS

DEFAULT_ALLOWED_APPS: frozenset[str] = frozenset({
    "chrome",
    "notepad",
    "calculator",
    "code",
    "vscode",
    "explorer",
    "spotify",
})

BLOCKED_SYSTEM_PATTERNS: tuple[re.Pattern[str], ...] = tuple(
    re.compile(pattern, re.IGNORECASE)
    for pattern in (
        r"ms-settings:",
        r"\bcontrol(\.exe)?\b",
        r"\bcontrol\s+panel\b",
        r"\bregedit(\.exe)?\b",
        r"\breg\s+(add|delete|import|export|save|restore)\b",
        r"\bhkey_(local_machine|current_user|classes_root)\b",
        r"\bhklm\\",
        r"\bhkcu\\",
        r"\btaskmgr(\.exe)?\b",
        r"\bcmd(\.exe)?\b",
        r"\bpowershell(\.exe)?\b",
        r"\bpwsh(\.exe)?\b",
        r"\bwscript(\.exe)?\b",
        r"\bcscript(\.exe)?\b",
        r"\brunas\b",
        r"-verb\s+runas",
        r"\buac\b",
        r"\bgpedit(\.msc)?\b",
        r"\bsecpol(\.msc)?\b",
        r"\bmmc(\.exe)?\b",
        r"\bbcdedit\b",
        r"\bdiskpart\b",
        r"\bnetsh\b",
        r"\bschtasks\b",
        r"\bsc\s+(config|delete|create|stop)\b",
        r"\bnet\s+(user|localgroup)\b",
        r"c:\\windows",
        r"c:\\program files",
        r"\bsystem32\b",
        r"\bsyswow64\b",
    )
)


@dataclass(frozen=True)
class PolicyDecision:
    """Result of evaluating a bridge action against PolicyGuard."""

    allowed: bool
    reason: str


class PolicyGuard:
    """Fail-closed local safety guard running on the Windows host."""

    def __init__(self, allowed_apps: set[str] | frozenset[str] | None = None) -> None:
        self.allowed_apps = frozenset(
            a.strip().lower() for a in (allowed_apps or DEFAULT_ALLOWED_APPS)
        )

    def _contains_blocked_pattern(self, *values: Any) -> str | None:
        combined = " ".join(str(v) for v in values if v is not None)
        for pattern in BLOCKED_SYSTEM_PATTERNS:
            if pattern.search(combined):
                return (
                    "Blocked by Windows PolicyGuard: modifying Windows settings, "
                    "registry, terminals, admin tools, or system directories is prohibited."
                )
        return None

    def validate_ui_action(
        self,
        action: str,
        params: dict[str, Any] | None = None,
        approval_token: str | None = None,
    ) -> PolicyDecision:
        """Validate a Windows UI automation action before execution."""
        normalized_action = action.strip().lower()
        params = params or {}

        if normalized_action not in SAFE_UI_ACTIONS:
            return PolicyDecision(
                allowed=False,
                reason=f"Unsupported or disallowed UI action '{action}'.",
            )

        blocked_reason = self._contains_blocked_pattern(normalized_action, params)
        if blocked_reason:
            return PolicyDecision(allowed=False, reason=blocked_reason)

        if normalized_action in MUTATING_UI_ACTIONS:
            token = (
                approval_token
                or params.get("approval_token")
                or params.get("action_id")
            )
            if not token or not str(token).strip():
                return PolicyDecision(
                    allowed=False,
                    reason=(
                        f"Refused: mutating UI action '{normalized_action}' requires a "
                        "non-empty approval_token from brain-server."
                    ),
                )

        if normalized_action == "open_app":
            app_name = str(params.get("app_name", "")).strip().lower()
            if not app_name or app_name not in self.allowed_apps:
                return PolicyDecision(
                    allowed=False,
                    reason=(
                        f"Application '{app_name}' is not in the allowed user-app whitelist: "
                        f"{sorted(self.allowed_apps)}."
                    ),
                )

        return PolicyDecision(allowed=True, reason="UI action permitted.")

    def validate_whatsapp_send(
        self,
        contact_name: str,
        text: str,
        approval_token: str | None,
        approval_verified: bool,
    ) -> PolicyDecision:
        """Refuse WhatsApp message sending unless approval_token is verified."""
        if not contact_name.strip() or not text.strip():
            return PolicyDecision(
                allowed=False,
                reason="Both contact_name and message text are required.",
            )
        if not approval_verified or not approval_token or not approval_token.strip():
            return PolicyDecision(
                allowed=False,
                reason="Refused: WhatsApp send requires a verified approval_token from brain-server.",
            )
        return PolicyDecision(allowed=True, reason="Verified WhatsApp send permitted.")
