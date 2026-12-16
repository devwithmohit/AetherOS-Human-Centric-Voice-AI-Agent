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

    def __init__(self, logged_in: bool = True) -> None:
        self.logged_in = logged_in
        self.chats: list[dict[str, Any]] = [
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
            {
                "contact": "AlreadyReadChat",
                "unread_count": 0,
                "last_message": "Thanks!",
            },
        ]
        self.sent_messages: list[dict[str, str]] = []

    def _ensure_logged_in(self) -> None:
        if not self.logged_in:
            raise RuntimeError("WhatsApp Web QR login required: scan QR code in Chromium window.")

    async def read_unread_chats(self, limit: int = 10) -> list[dict[str, Any]]:
        self._ensure_logged_in()
        # Only return chats that actually have unread_count > 0
        unread = [c for c in self.chats if int(c.get("unread_count", 0)) > 0]
        return unread[:limit]

    async def read_chat_messages(self, contact_name: str, limit: int = 5) -> list[dict[str, Any]]:
        self._ensure_logged_in()
        matches = [c for c in self.chats if contact_name.lower() in c["contact"].lower()]
        if not matches:
            return []
        return [{"sender": matches[0]["contact"], "text": matches[0]["last_message"]}][:limit]

    async def send_message(self, contact_name: str, text: str) -> dict[str, Any]:
        self._ensure_logged_in()
        # Simulate contact header verification
        known = [c["contact"] for c in self.chats if contact_name.lower() in c["contact"].lower()]
        if not known:
            raise ValueError(
                f"Active chat header mismatch: could not verify recipient '{contact_name}'."
            )
        entry = {"contact": known[0], "text": text}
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

    async def _ensure_logged_in(self, page: Any) -> None:
        """Verify chat list is visible; fail clearly if QR login screen is shown."""
        qr_el = await page.query_selector("canvas[aria-label*='Scan' i], [data-testid='qrcode']")
        chat_list = await page.query_selector("#pane-side, [data-testid='chat-list'], div[aria-label='Chat list']")
        if qr_el is not None and chat_list is None:
            raise RuntimeError("WhatsApp Web QR login required: please scan the QR code.")
        if chat_list is None:
            try:
                await page.wait_for_selector(
                    "#pane-side, [data-testid='chat-list'], div[aria-label='Chat list']",
                    timeout=15000,
                )
            except Exception as exc:
                raise RuntimeError("WhatsApp Web QR login required or chat list unavailable.") from exc

    async def _verify_active_header(self, page: Any, contact_name: str) -> str:
        """Verify the open conversation header matches the requested contact_name."""
        header = await page.wait_for_selector(
            "header span[title], [data-testid='conversation-info-header-chat-title']",
            timeout=10000,
        )
        header_title = ((await header.get_attribute("title")) or (await header.inner_text()) or "").strip()
        if contact_name.strip().lower() not in header_title.lower():
            raise ValueError(
                f"Active conversation header '{header_title}' does not match '{contact_name}'."
            )
        return header_title

    async def read_unread_chats(self, limit: int = 10) -> list[dict[str, Any]]:
        page = await self._ensure_page()
        await self._ensure_logged_in(page)

        rows = await page.query_selector_all("div[aria-label='Chat list'] > div, #pane-side [role='listitem']")
        unread: list[dict[str, Any]] = []
        for row in rows:
            if len(unread) >= limit:
                break
            badge = await row.query_selector(
                "span[aria-label*='unread' i], [data-testid='icon-unread-count']"
            )
            if badge is None:
                continue
            text = (await row.inner_text()).strip()
            lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
            if lines:
                unread.append({
                    "contact": lines[0],
                    "unread_badge": (await badge.inner_text()).strip() or "1",
                    "last_message": lines[-1] if len(lines) > 1 else "",
                })
        return unread

    async def read_chat_messages(self, contact_name: str, limit: int = 5) -> list[dict[str, Any]]:
        page = await self._ensure_page()
        await self._ensure_logged_in(page)
        search_box = await page.wait_for_selector("div[contenteditable='true'][data-tab='3']", timeout=15000)
        await search_box.fill(contact_name)
        await page.keyboard.press("Enter")
        await page.wait_for_timeout(800)
        await self._verify_active_header(page, contact_name)

        bubbles = await page.query_selector_all("div.message-in span.selectable-text")
        messages: list[dict[str, Any]] = []
        for bubble in bubbles[-limit:]:
            messages.append({"sender": contact_name, "text": (await bubble.inner_text()).strip()})
        return messages

    async def send_message(self, contact_name: str, text: str) -> dict[str, Any]:
        page = await self._ensure_page()
        await self._ensure_logged_in(page)
        search_box = await page.wait_for_selector("div[contenteditable='true'][data-tab='3']", timeout=15000)
        await search_box.fill(contact_name)
        await page.keyboard.press("Enter")
        await page.wait_for_timeout(600)
        verified_header = await self._verify_active_header(page, contact_name)

        msg_box = await page.wait_for_selector("div[contenteditable='true'][data-tab='10']", timeout=15000)
        await msg_box.fill(text)
        await page.keyboard.press("Enter")
        return {"sent": True, "contact": verified_header, "text": text}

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
