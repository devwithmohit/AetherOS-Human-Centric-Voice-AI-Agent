"""Persistent WhatsApp Web automation via Playwright Chromium."""

from pathlib import Path
from typing import Any, Protocol

from app.policy_guard import PolicyGuard


class WhatsAppBackend(Protocol):
    """Protocol allowing Playwright or mock backends for testing."""

    async def read_unread_chats(self, limit: int = 10) -> list[dict[str, Any]]: ...

    async def read_chat_messages(self, contact_name: str, limit: int = 5) -> list[dict[str, Any]]: ...

    async def send_message(self, contact_name: str, text: str) -> dict[str, Any]: ...


class MockWhatsAppBackend:
    """In-memory WhatsApp Web backend for Linux/WSL2 testing."""

    def __init__(self) -> None:
        self.unread_chats: list[dict[str, Any]] = [
            {
                "contact": "Aman",
                "unread_count": 2,
                "last_message": "Bhai aaj meeting kitne baje hai?",
            },
            {
                "contact": "Priya",
                "unread_count": 1,
                "last_message": "Please share the updated deck.",
            },
        ]
        self.sent_messages: list[dict[str, str]] = []

    async def read_unread_chats(self, limit: int = 10) -> list[dict[str, Any]]:
        return self.unread_chats[:limit]

    async def read_chat_messages(self, contact_name: str, limit: int = 5) -> list[dict[str, Any]]:
        matches = [c for c in self.unread_chats if contact_name.lower() in c["contact"].lower()]
        if not matches:
            return []
        return [{"sender": matches[0]["contact"], "text": matches[0]["last_message"]}][:limit]

    async def send_message(self, contact_name: str, text: str) -> dict[str, Any]:
        entry = {"contact": contact_name, "text": text}
        self.sent_messages.append(entry)
        return {"sent": True, **entry}


class PlaywrightWhatsAppBackend:
    """Persistent Chromium session (`launch_persistent_context`) for WhatsApp Web."""

    def __init__(self, profile_dir: str = ".whatsapp-session", headless: bool = False) -> None:
        self.profile_dir = str(Path(profile_dir).resolve())
        self.headless = headless
        self._playwright: Any = None
        self._context: Any = None
        self._page: Any = None

    async def _ensure_page(self) -> Any:
        if self._page is not None:
            return self._page

        from playwright.async_api import async_playwright

        self._playwright = await async_playwright().start()
        self._context = await self._playwright.chromium.launch_persistent_context(
            user_data_dir=self.profile_dir,
            headless=self.headless,
        )
        self._page = (
            self._context.pages[0]
            if self._context.pages
            else await self._context.new_page()
        )
        await self._page.goto("https://web.whatsapp.com", wait_until="domcontentloaded")
        return self._page

    async def read_unread_chats(self, limit: int = 10) -> list[dict[str, Any]]:
        page = await self._ensure_page()
        await page.wait_for_selector("div[aria-label='Chat list']", timeout=15000)
        rows = await page.query_selector_all("div[aria-label='Chat list'] > div")
        unread: list[dict[str, Any]] = []
        for row in rows[:limit]:
            text = (await row.inner_text()).strip()
            lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
            if lines:
                unread.append({
                    "contact": lines[0],
                    "last_message": lines[-1] if len(lines) > 1 else "",
                })
        return unread

    async def read_chat_messages(self, contact_name: str, limit: int = 5) -> list[dict[str, Any]]:
        page = await self._ensure_page()
        search_box = await page.wait_for_selector("div[contenteditable='true'][data-tab='3']", timeout=15000)
        await search_box.fill(contact_name)
        await page.keyboard.press("Enter")
        await page.wait_for_timeout(800)
        bubbles = await page.query_selector_all("div.message-in span.selectable-text")
        messages: list[dict[str, Any]] = []
        for bubble in bubbles[-limit:]:
            messages.append({"sender": contact_name, "text": (await bubble.inner_text()).strip()})
        return messages

    async def send_message(self, contact_name: str, text: str) -> dict[str, Any]:
        page = await self._ensure_page()
        search_box = await page.wait_for_selector("div[contenteditable='true'][data-tab='3']", timeout=15000)
        await search_box.fill(contact_name)
        await page.keyboard.press("Enter")
        msg_box = await page.wait_for_selector("div[contenteditable='true'][data-tab='10']", timeout=15000)
        await msg_box.fill(text)
        await page.keyboard.press("Enter")
        return {"sent": True, "contact": contact_name, "text": text}

    async def close(self) -> None:
        if self._context is not None:
            await self._context.close()
            self._context = None
            self._page = None
        if self._playwright is not None:
            await self._playwright.stop()
            self._playwright = None


class WhatsAppBot:
    """High-level WhatsApp controller enforcing PolicyGuard approval verification."""

    def __init__(
        self,
        profile_dir: str = ".whatsapp-session",
        backend: WhatsAppBackend | None = None,
        policy_guard: PolicyGuard | None = None,
    ) -> None:
        self.backend: WhatsAppBackend = backend or PlaywrightWhatsAppBackend(profile_dir=profile_dir)
        self.policy_guard = policy_guard or PolicyGuard()

    async def read_unread_chats(self, limit: int = 10) -> list[dict[str, Any]]:
        return await self.backend.read_unread_chats(limit=limit)

    async def read_chat_messages(self, contact_name: str, limit: int = 5) -> list[dict[str, Any]]:
        return await self.backend.read_chat_messages(contact_name=contact_name, limit=limit)

    def draft_reply_preview(self, contact_name: str, text: str) -> dict[str, Any]:
        return {
            "preview": True,
            "contact": contact_name,
            "text": text,
            "requires_approval": True,
        }

    async def send_whatsapp_message(
        self,
        contact_name: str,
        text: str,
        approval_token: str | None = None,
        approval_verified: bool = False,
    ) -> dict[str, Any]:
        """Execute send_message ONLY when approval_verified=True and token is present."""
        decision = self.policy_guard.validate_whatsapp_send(
            contact_name=contact_name,
            text=text,
            approval_token=approval_token,
            approval_verified=approval_verified,
        )
        if not decision.allowed:
            raise PermissionError(decision.reason)
        return await self.backend.send_message(contact_name=contact_name, text=text)
