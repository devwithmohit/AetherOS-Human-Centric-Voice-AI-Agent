"""Fail-closed Human-in-the-Loop safety gate and Windows policy blocklist.

Policy rules extracted from legacy safety-validator/config/policies.yaml and
hardened with strict Windows system settings, registry, and admin blocklists.
"""

from dataclasses import dataclass
from enum import Enum
import re
from typing import Any

from app.models import (
    ApprovalStatus,
    PendingApprovalRecord,
    create_pending_approval,
    get_pending_approval,
    update_approval_status,
)


class RiskLevel(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class Decision(str, Enum):
    ALLOW = "ALLOW"
    REQUIRE_APPROVAL = "REQUIRE_APPROVAL"
    BLOCK = "BLOCK"


# Extracted from safety-validator/config/policies.yaml
LOW_RISK_TOOLS: frozenset[str] = frozenset({
    "GENERAL_CHAT",
    "WHATSAPP_READ",
    "GET_WEATHER",
    "GET_TIME",
    "GET_DATE",
    "WEB_SEARCH",
    "GET_NEWS",
    "MEDIA_PLAYER",
    "VOLUME_CONTROL",
    "HELP",
    "GREETING",
    "FAREWELL",
    "JOKE",
    "FACT",
    "QUOTE",
    "MATH_CALCULATION",
    "UNIT_CONVERSION",
    "TRANSLATION",
})

# High-risk / external communication / OS actions requiring explicit approval
REQUIRE_CONFIRMATION_TOOLS: frozenset[str] = frozenset({
    "SEND_EMAIL",
    "SEND_MESSAGE",
    "WHATSAPP_SEND",
    "MAKE_CALL",
    "SYSTEM_CONTROL",
    "OPEN_APPLICATION",
    "CLOSE_APPLICATION",
    "FILE_OPERATION",
    "DEVICE_CONTROL",
    "OS_ACTION",
    "BROWSER_ACTION",
    "PAYMENT",
    "PURCHASE",
    "BOOKING",
    "SUBSCRIPTION",
})

# Critical tools that are always blocked
BLOCKED_TOOLS: frozenset[str] = frozenset({
    "SYSTEM_SHUTDOWN",
    "SYSTEM_RESTART",
    "FORMAT_DRIVE",
    "DELETE_FILE",
    "ADMIN_COMMAND",
    "DATABASE_MODIFY",
    "USER_ACCOUNT_MODIFY",
    "WINDOWS_REGISTRY_EDIT",
    "WINDOWS_SYSTEM_SETTINGS",
    "WINDOWS_ADMIN_CONFIG",
})

# Strict blocklist patterns preventing Windows system settings, registry, admin,
# path traversal, and destructive command modifications.
WINDOWS_AND_SYSTEM_BLOCKLIST_PATTERNS: tuple[re.Pattern[str], ...] = tuple(
    re.compile(pattern, re.IGNORECASE)
    for pattern in (
        # Windows Registry
        r"\bregedit\b",
        r"\breg\s+(add|delete|import|export|save|restore)\b",
        r"\bhkey_local_machine\b",
        r"\bhkey_current_user\b",
        r"\bhkey_classes_root\b",
        r"\bhklm\\",
        r"\bhkcu\\",
        r"\bwindows\s+registry\b",
        r"\bmodify\s+registry\b",
        r"\bedit\s+registry\b",
        # Windows System Settings & Admin Configs
        r"\bms-settings:",
        r"\bcontrol\.exe\b",
        r"\bgpedit(\.msc)?\b",
        r"\bsecpol(\.msc)?\b",
        r"\bmmc\.exe\b",
        r"\bbcdedit\b",
        r"\bdiskpart\b",
        r"\bnetsh\b",
        r"\bnet\s+user\b",
        r"\bnet\s+localgroup\b",
        r"\bsc\s+(config|delete|create|stop)\b",
        r"\bschtasks\b",
        r"\bpowershell\b.*-verb\s+runas",
        r"\brunas\b",
        r"\buac\b",
        r"\bdisable\s+(windows\s+)?(defender|firewall|antivirus)\b",
        r"\bchange\s+windows\s+(system\s+)?settings\b",
        r"\bmodify\s+windows\s+(system\s+)?settings\b",
        r"\bwindows\s+system\s+settings\b",
        r"\badmin\s+(config|configuration|privileges|command)\b",
        r"c:\\windows",
        r"c:\\program files",
        r"\bsystem32\b",
        # Destructive OS / File / Path Traversal patterns from policies.yaml
        r"\bformat\s+[a-z]:",
        r"\bshutdown\b",
        r"\brestart-computer\b",
        r"\brm\s+-rf\b",
        r"/etc/",
        r"/sys/",
        r"\.\./",
        r"\.\.\\",
    )
)


@dataclass(frozen=True)
class SafetyEvaluation:
    """Result of evaluating an action against the SafetyGate."""

    decision: Decision
    risk_level: RiskLevel
    reason: str
    action_type: str


class SafetyGate:
    """Fail-closed safety validator and SQLite-backed approval state machine."""

    def evaluate_action(
        self,
        action_type: str,
        target: str = "",
        payload: dict[str, Any] | None = None,
        raw_text: str = "",
    ) -> SafetyEvaluation:
        """Evaluate an action; blocks destructive/Windows admin ops and gates sensitive ops."""
        normalized_type = action_type.strip().upper()
        combined_input = " ".join(
            part for part in (normalized_type, target, raw_text, str(payload or "")) if part
        )

        # 1. Hard blocklist check (tool name or dangerous pattern)
        if normalized_type in BLOCKED_TOOLS:
            return SafetyEvaluation(
                decision=Decision.BLOCK,
                risk_level=RiskLevel.CRITICAL,
                reason=f"Action '{normalized_type}' is permanently blocked by security policy.",
                action_type=normalized_type,
            )

        for pattern in WINDOWS_AND_SYSTEM_BLOCKLIST_PATTERNS:
            if pattern.search(combined_input):
                return SafetyEvaluation(
                    decision=Decision.BLOCK,
                    risk_level=RiskLevel.CRITICAL,
                    reason=(
                        "Blocked by fail-closed security policy: Windows system settings, "
                        "registry, admin modifications, and destructive commands are prohibited."
                    ),
                    action_type=normalized_type,
                )

        # 2. High-risk / external communication / OS interaction -> require HITL approval
        if normalized_type in REQUIRE_CONFIRMATION_TOOLS:
            return SafetyEvaluation(
                decision=Decision.REQUIRE_APPROVAL,
                risk_level=RiskLevel.HIGH,
                reason=f"Action '{normalized_type}' requires explicit user approval before execution.",
                action_type=normalized_type,
            )

        # 3. Explicitly allowed low-risk actions
        if normalized_type in LOW_RISK_TOOLS:
            return SafetyEvaluation(
                decision=Decision.ALLOW,
                risk_level=RiskLevel.LOW,
                reason="Low-risk action permitted.",
                action_type=normalized_type,
            )

        # 4. Fail-closed default for any unrecognized action
        return SafetyEvaluation(
            decision=Decision.REQUIRE_APPROVAL,
            risk_level=RiskLevel.HIGH,
            reason=f"Unrecognized action '{normalized_type}' requires explicit approval (fail-closed).",
            action_type=normalized_type,
        )

    async def request_approval(
        self,
        db_path: str,
        session_id: str,
        action_type: str,
        target: str,
        payload: dict[str, Any],
        prompt_text: str,
    ) -> PendingApprovalRecord:
        """Create a PENDING approval record in SQLite."""
        return await create_pending_approval(
            db_path=db_path,
            session_id=session_id,
            action_type=action_type,
            target=target,
            payload=payload,
            risk_level=RiskLevel.HIGH.value,
            prompt_text=prompt_text,
        )

    async def resolve_approval(
        self,
        db_path: str,
        action_id: str,
        approve: bool,
        session_id: str | None = None,
    ) -> PendingApprovalRecord:
        """Transition a PENDING approval to APPROVED or REJECTED."""
        target_status = ApprovalStatus.APPROVED if approve else ApprovalStatus.REJECTED
        return await update_approval_status(
            db_path,
            action_id,
            target_status,
            session_id=session_id,
        )

    async def verify_approved(self, db_path: str, action_id: str) -> bool:
        """Return True only if action_id exists and is in APPROVED state."""
        record = await get_pending_approval(db_path, action_id)
        return record is not None and record.status == ApprovalStatus.APPROVED
