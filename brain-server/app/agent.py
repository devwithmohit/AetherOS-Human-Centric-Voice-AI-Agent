"""Core agent orchestrator with Google GenAI reasoning and fail-closed safety gating."""

from dataclasses import dataclass
import re
from typing import Any

from app.config import Settings
from app.models import ApprovalStatus, add_chat_message
from app.safety_gate import Decision, SafetyGate

try:
    from google import genai
except ImportError:  # pragma: no cover
    genai = None  # type: ignore[assignment]


_SENSITIVE_INTENT_RULES: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bwhatsapp\b|\bsend\s+(a\s+)?message\b|\btext\s+\w+", re.I), "WHATSAPP_SEND"),
    (re.compile(r"\bsend\s+(an\s+)?email\b|\bemail\s+\w+", re.I), "SEND_EMAIL"),
    (re.compile(r"\bmake\s+(a\s+)?call\b|\bcall\s+\w+", re.I), "MAKE_CALL"),
    (re.compile(r"\b(open|launch|start)\s+\w+", re.I), "OPEN_APPLICATION"),
    (re.compile(r"\b(close|quit|kill)\s+\w+", re.I), "CLOSE_APPLICATION"),
    (re.compile(r"\b(click|type|press|delete\s+file|move\s+file)\b", re.I), "OS_ACTION"),
)


@dataclass(frozen=True)
class DetectedIntent:
    action_type: str
    target: str


class AgentOrchestrator:
    """Coordinates user messages, safety evaluation, LLM reasoning, and approvals."""

    def __init__(self, settings: Settings, db_path: str | None = None) -> None:
        self.settings = settings
        self.db_path = db_path or settings.SQLITE_DB_PATH
        self.safety_gate = SafetyGate()

    def _detect_intent(self, text: str) -> DetectedIntent:
        """Classify user text into an action type for safety evaluation."""
        for pattern, action_type in _SENSITIVE_INTENT_RULES:
            if pattern.search(text):
                return DetectedIntent(action_type=action_type, target=text.strip())
        return DetectedIntent(action_type="GENERAL_CHAT", target="")

    async def _generate_llm_response(self, text: str) -> str:
        """Use Google GenAI when GEMINI_API_KEY is configured, otherwise clean fallback."""
        api_key = self.settings.GEMINI_API_KEY.strip()
        if api_key and genai is not None:
            try:
                client = genai.Client(api_key=api_key)
                response = await client.aio.models.generate_content(
                    model=self.settings.GEMINI_MODEL,
                    contents=text,
                )
                if response and getattr(response, "text", None):
                    return response.text.strip()
            except Exception as exc:
                return f"AetherOS (offline fallback — Gemini unavailable: {exc}): Received '{text}'."

        return f"AetherOS: Received your message: '{text}'."

    async def handle_message(self, session_id: str, text: str) -> dict[str, Any]:
        """Process a user message through SQLite logging, SafetyGate, and reasoning."""
        cleaned = text.strip()
        await add_chat_message(self.db_path, session_id, role="user", content=cleaned)

        intent = self._detect_intent(cleaned)
        evaluation = self.safety_gate.evaluate_action(
            action_type=intent.action_type,
            target=intent.target,
            payload={"raw_text": cleaned},
            raw_text=cleaned,
        )

        if evaluation.decision == Decision.BLOCK:
            await add_chat_message(
                self.db_path,
                session_id,
                role="assistant",
                content=evaluation.reason,
                metadata={"blocked": True, "action_type": evaluation.action_type},
            )
            return {
                "type": "response",
                "session_id": session_id,
                "text": evaluation.reason,
                "blocked": True,
                "requires_approval": False,
                "action_type": evaluation.action_type,
            }

        if evaluation.decision == Decision.REQUIRE_APPROVAL:
            prompt_text = (
                f"Approval required for {evaluation.action_type}: '{cleaned}'. "
                "Please approve or reject this action before execution."
            )
            record = await self.safety_gate.request_approval(
                db_path=self.db_path,
                session_id=session_id,
                action_type=evaluation.action_type,
                target=intent.target,
                payload={"raw_text": cleaned},
                prompt_text=prompt_text,
            )
            await add_chat_message(
                self.db_path,
                session_id,
                role="assistant",
                content=prompt_text,
                metadata={
                    "requires_approval": True,
                    "action_id": record.action_id,
                    "action_type": record.action_type,
                },
            )
            return {
                "type": "response",
                "session_id": session_id,
                "text": prompt_text,
                "blocked": False,
                "requires_approval": True,
                "action_id": record.action_id,
                "action_type": record.action_type,
                "status": record.status.value,
            }

        reply_text = await self._generate_llm_response(cleaned)
        await add_chat_message(
            self.db_path,
            session_id,
            role="assistant",
            content=reply_text,
            metadata={"action_type": evaluation.action_type},
        )
        return {
            "type": "response",
            "session_id": session_id,
            "text": reply_text,
            "blocked": False,
            "requires_approval": False,
            "action_type": evaluation.action_type,
        }

    async def handle_approval(
        self,
        session_id: str,
        action_id: str,
        approve: bool,
    ) -> dict[str, Any]:
        """Resolve a pending approval and return execution/cancellation status."""
        record = await self.safety_gate.resolve_approval(
            db_path=self.db_path,
            action_id=action_id,
            approve=approve,
        )

        if record.status == ApprovalStatus.APPROVED:
            reply_text = (
                f"Action '{record.action_type}' ({record.action_id}) approved. "
                "Ready for execution via Windows Bridge."
            )
            executed = True
        else:
            reply_text = f"Action '{record.action_type}' ({record.action_id}) rejected and cancelled."
            executed = False

        await add_chat_message(
            self.db_path,
            session_id,
            role="assistant",
            content=reply_text,
            metadata={"action_id": record.action_id, "status": record.status.value},
        )
        return {
            "type": "response",
            "session_id": session_id,
            "action_id": record.action_id,
            "action_type": record.action_type,
            "status": record.status.value,
            "executed": executed,
            "text": reply_text,
        }
