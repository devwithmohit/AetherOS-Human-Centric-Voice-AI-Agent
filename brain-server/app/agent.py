"""Core agent orchestrator with Google GenAI, mid-task clarifications, and HITL approvals."""

from dataclasses import dataclass
import re
from typing import Any

from app.config import Settings
from app.models import (
    ApprovalStatus,
    add_chat_message,
    clear_pending_clarification,
    get_latest_pending_approval,
    get_pending_clarification,
    set_pending_clarification,
)
from app.routers.voice import synthesize_tts_base64
from app.safety_gate import Decision, SafetyGate

try:
    from google import genai
except ImportError:  # pragma: no cover
    genai = None  # type: ignore[assignment]


_SENSITIVE_INTENT_RULES: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bwhatsapp\b|\bsend\s+(a\s+)?message\b|\bmessage\s+bhej", re.I), "WHATSAPP_SEND"),
    (re.compile(r"\bsend\s+(an\s+)?email\b|\bemail\s+\w+", re.I), "SEND_EMAIL"),
    (re.compile(r"\bmake\s+(a\s+)?call\b|\bcall\s+\w+", re.I), "MAKE_CALL"),
    (re.compile(r"\b(open|launch|start)\s+\w+", re.I), "OPEN_APPLICATION"),
    (re.compile(r"\b(close|quit|kill)\s+\w+", re.I), "CLOSE_APPLICATION"),
    (re.compile(r"\b(click|type|press|delete\s+file|move\s+file)\b", re.I), "OS_ACTION"),
)

_VOICE_APPROVE_PATTERNS: frozenset[str] = frozenset({
    "yes",
    "yeah",
    "yep",
    "approve",
    "approved",
    "confirm",
    "confirmed",
    "ok",
    "okay",
    "haan",
    "ha",
    "haan bhej do",
    "bhej do",
    "kar do",
    "send it",
    "proceed",
})

_VOICE_REJECT_PATTERNS: frozenset[str] = frozenset({
    "no",
    "nope",
    "reject",
    "rejected",
    "cancel",
    "cancelled",
    "mat bhejo",
    "nahi",
    "na",
    "ruko",
    "stop",
    "abort",
})


@dataclass(frozen=True)
class DetectedIntent:
    action_type: str
    target: str


def _parse_whatsapp_details(text: str) -> tuple[str | None, str | None]:
    """Extract recipient and message body from English/Hinglish WhatsApp commands."""
    recipient: str | None = None
    message: str | None = None

    # e.g. "to Alice saying hello" / "to Bob: hi" / "Alice ko hello bhejo"
    rec_match = re.search(
        r"\b(?:to|ko)\s+([A-Za-z0-9_@.-]+(?:\s+[A-Za-z0-9_@.-]+)?)(?=\s+(?:saying|that|message|ki|:|$))",
        text,
        re.IGNORECASE,
    )
    if rec_match:
        candidate = rec_match.group(1).strip()
        if candidate.lower() not in {"whatsapp", "message", "par", "pe"}:
            recipient = candidate

    msg_match = re.search(
        r"(?:\bsaying\b|\bmessage\b\s*:?|\bthat\b|:)\s+(.+)$",
        text,
        re.IGNORECASE,
    )
    if msg_match:
        candidate_msg = msg_match.group(1).strip().strip("\"'")
        if candidate_msg and candidate_msg.lower() not in {"bhej do", "bhejo", "send"}:
            message = candidate_msg

    return recipient, message


def _normalize_voice_decision(text: str) -> bool | None:
    """Return True for voice/text approval, False for rejection, None otherwise."""
    cleaned = re.sub(r"[.!?,]+$", "", text.strip().lower())
    if cleaned in _VOICE_APPROVE_PATTERNS:
        return True
    if cleaned in _VOICE_REJECT_PATTERNS:
        return False
    return None


class AgentOrchestrator:
    """Coordinates user messages, clarifications, safety evaluation, LLM reasoning, and TTS."""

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

    async def _maybe_synthesize_audio(
        self,
        text: str,
        voice_reply: bool,
        voice: str | None = None,
    ) -> str | None:
        """Synthesize base64 MP3 audio when voice_reply=True, degrading gracefully offline."""
        if not voice_reply or not text.strip():
            return None
        chosen_voice = voice or self.settings.TTS_DEFAULT_VOICE
        try:
            return await synthesize_tts_base64(text=text, voice=chosen_voice)
        except Exception:
            return None

    async def _build_reply(
        self,
        session_id: str,
        text: str,
        *,
        voice_reply: bool = False,
        voice: str | None = None,
        requires_approval: bool = False,
        action_id: str | None = None,
        action_type: str | None = None,
        risk_level: str | None = None,
        status: str | None = None,
        clarification_needed: bool = False,
        blocked: bool = False,
        executed: bool | None = None,
    ) -> dict[str, Any]:
        audio_b64 = await self._maybe_synthesize_audio(text, voice_reply=voice_reply, voice=voice)
        payload: dict[str, Any] = {
            "type": "assistant_message",
            "session_id": session_id,
            "text": text,
            "audio_base64": audio_b64,
            "requires_approval": requires_approval,
            "action_id": action_id,
            "action_type": action_type,
            "risk_level": risk_level,
            "status": status,
            "clarification_needed": clarification_needed,
            "blocked": blocked,
        }
        if executed is not None:
            payload["executed"] = executed
        return payload

    async def _handle_clarification_followup(
        self,
        session_id: str,
        text: str,
        voice_reply: bool,
        voice: str | None,
    ) -> dict[str, Any] | None:
        """Resume an incomplete action if a pending clarification exists for this session."""
        clarification = await get_pending_clarification(self.db_path, session_id)
        if clarification is None:
            return None

        if _normalize_voice_decision(text) is False:
            await clear_pending_clarification(self.db_path, session_id)
            cancel_text = f"Cancelled pending {clarification.action_type} request."
            await add_chat_message(self.db_path, session_id, role="assistant", content=cancel_text)
            return await self._build_reply(
                session_id,
                cancel_text,
                voice_reply=voice_reply,
                voice=voice,
                action_type=clarification.action_type,
            )

        partial = dict(clarification.partial_data)
        recipient, msg_body = _parse_whatsapp_details(text)

        if "recipient" in clarification.missing_fields and not partial.get("recipient"):
            partial["recipient"] = recipient or text.strip()
        elif "message" in clarification.missing_fields and not partial.get("message"):
            partial["message"] = msg_body or text.strip()

        still_missing = [
            field for field in ("recipient", "message") if not partial.get(field)
        ]
        if still_missing:
            prompt_text = (
                f"Got it (recipient: {partial.get('recipient')}). "
                "What message should I send?"
            )
            await set_pending_clarification(
                db_path=self.db_path,
                session_id=session_id,
                action_type=clarification.action_type,
                missing_fields=still_missing,
                partial_data=partial,
                prompt_text=prompt_text,
            )
            await add_chat_message(self.db_path, session_id, role="assistant", content=prompt_text)
            return await self._build_reply(
                session_id,
                prompt_text,
                voice_reply=voice_reply,
                voice=voice,
                action_type=clarification.action_type,
                clarification_needed=True,
            )

        await clear_pending_clarification(self.db_path, session_id)
        summary = f"Send WhatsApp message to {partial['recipient']}: '{partial['message']}'"
        prompt_text = (
            f"Approval required for {clarification.action_type}: {summary}. "
            "Please approve or reject this action before execution."
        )
        record = await self.safety_gate.request_approval(
            db_path=self.db_path,
            session_id=session_id,
            action_type=clarification.action_type,
            target=str(partial["recipient"]),
            payload=partial,
            prompt_text=prompt_text,
        )
        await add_chat_message(
            self.db_path,
            session_id,
            role="assistant",
            content=prompt_text,
            metadata={"requires_approval": True, "action_id": record.action_id},
        )
        return await self._build_reply(
            session_id,
            prompt_text,
            voice_reply=voice_reply,
            voice=voice,
            requires_approval=True,
            action_id=record.action_id,
            action_type=record.action_type,
            risk_level=record.risk_level,
            status=record.status.value,
        )

    async def handle_message(
        self,
        session_id: str,
        text: str,
        voice_reply: bool = False,
        voice: str | None = None,
    ) -> dict[str, Any]:
        """Process a user message through voice approvals, clarifications, SafetyGate, and LLM."""
        cleaned = text.strip()
        await add_chat_message(self.db_path, session_id, role="user", content=cleaned)

        # 1. Hands-free voice/text approval resolution if a PENDING approval exists
        pending_approval = await get_latest_pending_approval(self.db_path, session_id)
        if pending_approval is not None:
            voice_decision = _normalize_voice_decision(cleaned)
            if voice_decision is not None:
                return await self.handle_approval(
                    session_id=session_id,
                    action_id=pending_approval.action_id,
                    approve=voice_decision,
                    voice_reply=voice_reply,
                    voice=voice,
                )

        # 2. Resume any active mid-task clarification
        clarification_reply = await self._handle_clarification_followup(
            session_id=session_id,
            text=cleaned,
            voice_reply=voice_reply,
            voice=voice,
        )
        if clarification_reply is not None:
            return clarification_reply

        # 3. Intent detection & fail-closed SafetyGate evaluation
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
            return await self._build_reply(
                session_id,
                evaluation.reason,
                voice_reply=voice_reply,
                voice=voice,
                action_type=evaluation.action_type,
                risk_level=evaluation.risk_level.value,
                blocked=True,
            )

        # 4. Mid-task clarification for incomplete WhatsApp commands
        if evaluation.action_type == "WHATSAPP_SEND":
            recipient, msg_body = _parse_whatsapp_details(cleaned)
            missing: list[str] = []
            partial: dict[str, Any] = {}
            if recipient:
                partial["recipient"] = recipient
            else:
                missing.append("recipient")
            if msg_body:
                partial["message"] = msg_body
            else:
                missing.append("message")

            if missing:
                if "recipient" in missing and "message" in missing:
                    prompt_text = (
                        "Who would you like to send the WhatsApp message to, "
                        "and what should the message say?"
                    )
                elif "recipient" in missing:
                    prompt_text = "Who should I send this WhatsApp message to?"
                else:
                    prompt_text = f"What message should I send to {recipient}?"

                await set_pending_clarification(
                    db_path=self.db_path,
                    session_id=session_id,
                    action_type="WHATSAPP_SEND",
                    missing_fields=missing,
                    partial_data=partial,
                    prompt_text=prompt_text,
                )
                await add_chat_message(
                    self.db_path,
                    session_id,
                    role="assistant",
                    content=prompt_text,
                    metadata={"clarification_needed": True, "missing": missing},
                )
                return await self._build_reply(
                    session_id,
                    prompt_text,
                    voice_reply=voice_reply,
                    voice=voice,
                    action_type="WHATSAPP_SEND",
                    clarification_needed=True,
                )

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
            return await self._build_reply(
                session_id,
                prompt_text,
                voice_reply=voice_reply,
                voice=voice,
                requires_approval=True,
                action_id=record.action_id,
                action_type=record.action_type,
                risk_level=record.risk_level,
                status=record.status.value,
            )

        # 5. Low-risk general chat / reasoning
        reply_text = await self._generate_llm_response(cleaned)
        await add_chat_message(
            self.db_path,
            session_id,
            role="assistant",
            content=reply_text,
            metadata={"action_type": evaluation.action_type},
        )
        return await self._build_reply(
            session_id,
            reply_text,
            voice_reply=voice_reply,
            voice=voice,
            action_type=evaluation.action_type,
            risk_level=evaluation.risk_level.value,
        )

    async def handle_approval(
        self,
        session_id: str,
        action_id: str,
        approve: bool,
        voice_reply: bool = False,
        voice: str | None = None,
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
            reply_text = (
                f"Action '{record.action_type}' ({record.action_id}) rejected and cancelled."
            )
            executed = False

        await add_chat_message(
            self.db_path,
            session_id,
            role="assistant",
            content=reply_text,
            metadata={"action_id": record.action_id, "status": record.status.value},
        )
        return await self._build_reply(
            session_id,
            reply_text,
            voice_reply=voice_reply,
            voice=voice,
            requires_approval=False,
            action_id=record.action_id,
            action_type=record.action_type,
            risk_level=record.risk_level,
            status=record.status.value,
            executed=executed,
        )
