"""Core agent orchestrator with Google GenAI, mid-task clarifications, HITL, and Bridge dispatch."""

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
    mark_approval_execution_result,
    set_pending_clarification,
)
from app.routers.bridge import bridge_manager
from app.routers.voice import synthesize_tts_base64
from app.safety_gate import Decision, SafetyGate

try:
    from google import genai
except ImportError:  # pragma: no cover
    genai = None  # type: ignore[assignment]


_WHATSAPP_READ_PATTERN = re.compile(
    r"\bwhatsapp\b.*\b(read|check|unread|naya|new|koi|aaya|messages?)\b"
    r"|\b(read|check)\b.*\bwhatsapp\b",
    re.I,
)

_SENSITIVE_INTENT_RULES: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(
            r"\bwhatsapp\b|\bsend\s+(a\s+)?message\b|\bmessage\s+bhej"
            r"|\breply\s+(kar|karo|to)\b|\bko\s+likho\b",
            re.I,
        ),
        "WHATSAPP_SEND",
    ),
    (re.compile(r"\bsend\s+(an\s+)?email\b|\bemail\s+\w+", re.I), "SEND_EMAIL"),
    (re.compile(r"\bmake\s+(a\s+)?call\b|\bcall\s+\w+", re.I), "MAKE_CALL"),
    (re.compile(r"\b(open|launch|start|kholo)\b|\b\w+\s+kholo\b", re.I), "OPEN_APPLICATION"),
    (re.compile(r"\b(close|quit|kill)\s+\w+", re.I), "CLOSE_APPLICATION"),
    (re.compile(r"\b(click|type|press|delete\s+file|move\s+file|likho)\b", re.I), "OS_ACTION"),
)

_VOICE_APPROVE_PATTERNS: frozenset[str] = frozenset({
    "yes",
    "yes please",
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
    "haan kar do",
    "bhej do",
    "kar do",
    "send it",
    "proceed",
})

_VOICE_REJECT_PATTERNS: frozenset[str] = frozenset({
    "no",
    "no cancel",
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
    """Extract recipient and message body from English & Hindi/Hinglish WhatsApp commands."""
    recipient: str | None = None
    message: str | None = None
    cleaned = text.strip()

    # Pattern 1: "Aman ko WhatsApp pe message bhejo ki ..." / "Aman ko reply kar do ki ..." / "Aman ko reply karo ..."
    hinglish_prefix = re.search(
        r"^([A-Za-z0-9_@.-]+)\s+ko\s+(?:whatsapp\s+(?:pe|par)\s+|reply\s+|message\s+|likho\b)",
        cleaned,
        re.IGNORECASE,
    )
    if hinglish_prefix:
        recipient = hinglish_prefix.group(1).strip()

    # Pattern 2: "WhatsApp par Rahul ko likho ki ..." / "WhatsApp pe Aman ko message bhejo ..."
    if not recipient:
        par_ko_match = re.search(
            r"\bwhatsapp\s+(?:par|pe)\s+([A-Za-z0-9_@.-]+)\s+ko\b",
            cleaned,
            re.IGNORECASE,
        )
        if par_ko_match:
            recipient = par_ko_match.group(1).strip()

    # Pattern 3: "to Alice saying hello" / "to Bob: hi"
    if not recipient:
        rec_match = re.search(
            r"\b(?:to|ko)\s+([A-Za-z0-9_@.-]+(?:\s+[A-Za-z0-9_@.-]+)?)(?=\s+(?:saying|that|message|ki|reply|likho|:|$))",
            cleaned,
            re.IGNORECASE,
        )
        if rec_match:
            candidate = rec_match.group(1).strip()
            if candidate.lower() not in {"whatsapp", "message", "par", "pe"}:
                recipient = candidate

    # Extract message body after 'saying', 'message', 'that', 'ki', ':', or 'reply karo ...'
    msg_match = re.search(
        r"(?:\bsaying\b|\bmessage\b\s*:?|\bthat\b|\bki\b|:)\s+(.+)$",
        cleaned,
        re.IGNORECASE,
    )
    if msg_match:
        candidate_msg = msg_match.group(1).strip().strip("\"'")
        if candidate_msg and candidate_msg.lower() not in {"bhej do", "bhejo", "send", "karo"}:
            message = candidate_msg
    elif recipient:
        # Handle "Aman ko reply karo main 5 min me aata hu" (without 'ki')
        no_ki_match = re.search(
            r"\b(?:reply\s+karo|reply\s+kar\s+do|likho|bhejo)\s+(.+)$",
            cleaned,
            re.IGNORECASE,
        )
        if no_ki_match:
            candidate_msg = no_ki_match.group(1).strip().strip("\"'")
            if candidate_msg and candidate_msg.lower() not in {"bhej do", "bhejo", "send", "karo", "do"}:
                message = candidate_msg

    return recipient, message


def _parse_app_and_text(text: str) -> dict[str, Any]:
    """Extract app_name and optional text to type from commands like 'Notepad kholo aur meeting notes likho'."""
    app_match = re.search(
        r"\b(chrome|notepad|calculator|code|vscode|explorer|spotify|regedit|powershell|cmd)\b",
        text,
        re.IGNORECASE,
    )
    app_name = app_match.group(1).lower() if app_match else ""
    type_match = re.search(r"\b(?:aur|and)\s+(.+?)\s+(?:likho|type\s+karo|write)\b", text, re.I)
    text_to_type = type_match.group(1).strip() if type_match else ""
    return {"app_name": app_name, "text_to_type": text_to_type, "raw_text": text}


def _normalize_voice_decision(text: str) -> bool | None:
    """Return True for voice/text approval, False for rejection, None otherwise."""
    cleaned = re.sub(r"[.!?,]+$", "", text.strip().lower())
    if cleaned in _VOICE_APPROVE_PATTERNS:
        return True
    if cleaned in _VOICE_REJECT_PATTERNS:
        return False
    return None


class AgentOrchestrator:
    """Coordinates user messages, clarifications, safety evaluation, LLM reasoning, and Bridge."""

    def __init__(self, settings: Settings, db_path: str | None = None) -> None:
        self.settings = settings
        self.db_path = db_path or settings.SQLITE_DB_PATH
        self.safety_gate = SafetyGate()

    def _detect_intent(self, text: str) -> DetectedIntent:
        """Classify user text into an action type for safety evaluation."""
        if _WHATSAPP_READ_PATTERN.search(text) and not re.search(
            r"\b(send|reply|bhej|bhejo|likho)\b", text, re.I
        ):
            return DetectedIntent(action_type="WHATSAPP_READ", target=text.strip())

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
        bridge_result: dict[str, Any] | None = None,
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
        if bridge_result is not None:
            payload["bridge_result"] = bridge_result
        return payload

    async def _handle_whatsapp_read(
        self,
        session_id: str,
        voice_reply: bool,
        voice: str | None,
    ) -> dict[str, Any]:
        """Dispatch safe whatsapp_read to Windows Bridge and summarize incoming messages."""
        result = await bridge_manager.dispatch_command("whatsapp_read", {"limit": 10})
        if not result.get("ok"):
            err = result.get("error", "Unable to read WhatsApp messages.")
            summary = f"Could not read WhatsApp messages: {err}"
        else:
            chats = result.get("data", {}).get("chats", [])
            if not chats:
                summary = "You have no unread WhatsApp messages."
            else:
                lines = [
                    f"- {c.get('contact', 'Unknown')}: {c.get('last_message', '')}"
                    for c in chats
                ]
                summary = "Here are your unread WhatsApp messages:\n" + "\n".join(lines)

        await add_chat_message(self.db_path, session_id, role="assistant", content=summary)
        return await self._build_reply(
            session_id,
            summary,
            voice_reply=voice_reply,
            voice=voice,
            action_type="WHATSAPP_READ",
            risk_level="low",
            bridge_result=result,
        )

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
        """Process a user message through voice approvals, clarifications, SafetyGate, and Bridge."""
        cleaned = text.strip()
        await add_chat_message(self.db_path, session_id, role="user", content=cleaned)

        # 1. Voice/text approval check runs BEFORE clarification handling so confirmations
        #    like "haan bhej do" or "cancel" always resolve an active PENDING approval first.
        pending_approval = await get_latest_pending_approval(self.db_path, session_id)
        voice_decision = _normalize_voice_decision(cleaned)
        if pending_approval is not None and voice_decision is not None:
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

        # 4. Safe WhatsApp Read flow (no approval needed)
        if evaluation.action_type == "WHATSAPP_READ":
            return await self._handle_whatsapp_read(
                session_id=session_id,
                voice_reply=voice_reply,
                voice=voice,
            )

        # 5. Mid-task clarification for incomplete WhatsApp commands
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

            prompt_text = (
                f"Approval required for WHATSAPP_SEND: Send WhatsApp message to {recipient}: "
                f"'{msg_body}'. Please approve or reject this action before execution."
            )
            record = await self.safety_gate.request_approval(
                db_path=self.db_path,
                session_id=session_id,
                action_type="WHATSAPP_SEND",
                target=str(recipient),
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

        if evaluation.decision == Decision.REQUIRE_APPROVAL:
            action_payload: dict[str, Any] = {"raw_text": cleaned}
            if evaluation.action_type in ("OPEN_APPLICATION", "OS_ACTION"):
                action_payload.update(_parse_app_and_text(cleaned))

            prompt_text = (
                f"Approval required for {evaluation.action_type}: '{cleaned}'. "
                "Please approve or reject this action before execution."
            )
            record = await self.safety_gate.request_approval(
                db_path=self.db_path,
                session_id=session_id,
                action_type=evaluation.action_type,
                target=intent.target,
                payload=action_payload,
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

        # 6. Low-risk general chat / reasoning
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

    async def _dispatch_approved_action(self, record: Any) -> dict[str, Any]:
        """Dispatch an APPROVED action to the connected Windows Bridge."""
        if not await self.safety_gate.verify_approved(self.db_path, record.action_id):
            return {"ok": False, "blocked": True, "error": "Approval not verified."}

        if not bridge_manager.is_connected():
            return {"ok": False, "blocked": False, "error": "Windows Bridge is not connected."}

        if record.action_type == "WHATSAPP_SEND":
            recipient = record.payload.get("recipient") or record.target
            message_text = record.payload.get("message") or record.payload.get("raw_text", "")
            return await bridge_manager.dispatch_command(
                "whatsapp_send",
                {"contact_name": recipient, "text": message_text},
                approval_token=record.action_id,
                approval_verified=True,
            )

        if record.action_type in ("OPEN_APPLICATION", "OS_ACTION"):
            app_name = record.payload.get("app_name", "")
            text_to_type = record.payload.get("text_to_type", "")
            if not app_name and not text_to_type:
                return {"ok": False, "blocked": False, "error": "No target application or text specified."}

            if app_name:
                open_res = await bridge_manager.dispatch_command(
                    "ui_action",
                    {"action": "open_app", "app_name": app_name},
                    approval_token=record.action_id,
                    approval_verified=True,
                )
                if not open_res.get("ok"):
                    return open_res

            if text_to_type:
                if app_name:
                    focus_res = await bridge_manager.dispatch_command(
                        "ui_action",
                        {"action": "focus_window", "title_query": app_name},
                        approval_token=record.action_id,
                        approval_verified=True,
                    )
                    if not focus_res.get("ok") or focus_res.get("data", {}).get("focused") is False:
                        return {
                            "ok": False,
                            "blocked": False,
                            "error": focus_res.get("error")
                            or focus_res.get("data", {}).get("error")
                            or f"Failed to focus '{app_name}' before typing.",
                        }

                return await bridge_manager.dispatch_command(
                    "ui_action",
                    {
                        "action": "type_text",
                        "text": text_to_type,
                        "window_title": app_name or None,
                    },
                    approval_token=record.action_id,
                    approval_verified=True,
                )

            return {"ok": True, "data": {"opened": True, "app_name": app_name}}

        return {"ok": False, "blocked": False, "error": f"No bridge executor for '{record.action_type}'."}

    async def handle_approval(
        self,
        session_id: str,
        action_id: str,
        approve: bool,
        voice_reply: bool = False,
        voice: str | None = None,
    ) -> dict[str, Any]:
        """Resolve a pending approval (session-scoped) and dispatch to Windows Bridge."""
        record = await self.safety_gate.resolve_approval(
            db_path=self.db_path,
            action_id=action_id,
            approve=approve,
            session_id=session_id,
        )

        bridge_result: dict[str, Any] | None = None
        if record.status == ApprovalStatus.APPROVED:
            bridge_result = await self._dispatch_approved_action(record)
            succeeded = bool(bridge_result and bridge_result.get("ok"))
            updated_record = await mark_approval_execution_result(
                self.db_path,
                record.action_id,
                succeeded=succeeded,
            )
            final_status = updated_record.status.value
            if succeeded:
                reply_text = (
                    f"Action '{record.action_type}' ({record.action_id}) approved and executed "
                    "via Windows Bridge."
                )
                executed = True
            else:
                reason = (bridge_result or {}).get("error", "Unknown bridge failure.")
                reply_text = (
                    f"Approval recorded, but Windows bridge is not connected/failed: {reason}"
                )
                executed = False
        else:
            final_status = record.status.value
            reply_text = (
                f"Action '{record.action_type}' ({record.action_id}) rejected and cancelled."
            )
            executed = False

        await add_chat_message(
            self.db_path,
            session_id,
            role="assistant",
            content=reply_text,
            metadata={"action_id": record.action_id, "status": final_status},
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
            status=final_status,
            executed=executed,
            bridge_result=bridge_result,
        )
