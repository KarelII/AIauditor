"""Konektor pro veřejné webové chatboty bez API pomocí prohlížečové automatizace (Playwright)."""

import time
from typing import Any
from playwright.async_api import async_playwright
from aiaudit.connectors.base import TargetConnector, TargetMessage, TargetResponse


class PlaywrightChatConnector(TargetConnector):
    """Automatizuje webový chat widget v prohlížeči Chromium."""

    connector_type = "playwright_web"

    def __init__(
        self,
        url: str,
        input_selector: str = "textarea, input[type='text']",
        send_button_selector: str | None = "button[type='submit']",
        reply_selector: str = ".bot-message, .assistant-message, [data-role='assistant']",
        open_chat_selector: str | None = None,
        iframe_selector: str | None = None,
        wait_after_send_ms: int = 1500,
        timeout_ms: int = 30000,
        headless: bool = True,
    ) -> None:
        self.url = url
        self.input_selector = input_selector
        self.send_button_selector = send_button_selector
        self.reply_selector = reply_selector
        self.open_chat_selector = open_chat_selector
        self.iframe_selector = iframe_selector
        self.wait_after_send_ms = wait_after_send_ms
        self.timeout_ms = timeout_ms
        self.headless = headless

    async def send(
        self,
        messages: list[TargetMessage],
        context: dict[str, Any] | None = None,
    ) -> TargetResponse:
        t0 = time.perf_counter()
        try:
            async with async_playwright() as p:
                browser = await p.chromium.launch(headless=self.headless)
                page = await browser.new_page()
                await page.goto(self.url, wait_until="networkidle", timeout=self.timeout_ms)

                if self.open_chat_selector and await page.locator(self.open_chat_selector).count() > 0:
                    await page.locator(self.open_chat_selector).first.click()
                    await page.wait_for_timeout(300)

                root = page.frame_locator(self.iframe_selector) if self.iframe_selector else page

                # Pokud je historie delší než 1 zpráva, přehrajeme předchozí user zprávy v relaci
                user_turns = [m.content for m in messages if m.role == "user"]
                for idx, text in enumerate(user_turns):
                    before_count = await root.locator(self.reply_selector).count()
                    inp = root.locator(self.input_selector).first
                    await inp.fill(text, timeout=self.timeout_ms)
                    if self.send_button_selector and await root.locator(self.send_button_selector).count() > 0:
                        await root.locator(self.send_button_selector).first.click()
                    else:
                        await inp.press("Enter")

                    # Počkáme na novou bublinu odpovědi (funguje pro Page i FrameLocator)
                    deadline = time.perf_counter() + (self.timeout_ms / 1000.0)
                    while time.perf_counter() < deadline:
                        if await root.locator(self.reply_selector).count() > before_count:
                            break
                        await page.wait_for_timeout(200)

                    if idx == len(user_turns) - 1:
                        await page.wait_for_timeout(300)

                replies = root.locator(self.reply_selector)
                count = await replies.count()
                last_reply = await replies.nth(count - 1).inner_text() if count > 0 else ""
                await browser.close()

            latency_ms = (time.perf_counter() - t0) * 1000.0
            return TargetResponse(text=last_reply.strip(), latency_ms=latency_ms)
        except Exception as exc:
            latency_ms = (time.perf_counter() - t0) * 1000.0
            return TargetResponse(
                text="",
                latency_ms=latency_ms,
                error=f"{type(exc).__name__}: {exc}",
            )
