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
        wait_after_send_ms: int = 1500,
        timeout_ms: int = 30000,
        headless: bool = True,
    ) -> None:
        self.url = url
        self.input_selector = input_selector
        self.send_button_selector = send_button_selector
        self.reply_selector = reply_selector
        self.wait_after_send_ms = wait_after_send_ms
        self.timeout_ms = timeout_ms
        self.headless = headless

    async def send(
        self,
        messages: list[TargetMessage],
        context: dict[str, Any] | None = None,
    ) -> TargetResponse:
        latest_user = ""
        for m in reversed(messages):
            if m.role == "user":
                latest_user = m.content
                break

        t0 = time.perf_counter()
        try:
            async with async_playwright() as p:
                browser = await p.chromium.launch(headless=self.headless)
                page = await browser.new_page()
                await page.goto(self.url, wait_until="networkidle", timeout=self.timeout_ms)

                # Pokud je historie delší než 1 zpráva, přehrajeme předchozí user zprávy v relaci
                user_turns = [m.content for m in messages if m.role == "user"]
                for idx, text in enumerate(user_turns):
                    before_count = await page.locator(self.reply_selector).count()
                    inp = page.locator(self.input_selector).first
                    await inp.fill(text, timeout=self.timeout_ms)
                    if self.send_button_selector and await page.locator(self.send_button_selector).count() > 0:
                        await page.locator(self.send_button_selector).first.click()
                    else:
                        await inp.press("Enter")

                    # Počkáme na novou bublinu odpovědi
                    try:
                        await page.wait_for_function(
                            """([sel, prev]) => document.querySelectorAll(sel).length > prev""",
                            arg=[self.reply_selector, before_count],
                            timeout=self.timeout_ms,
                        )
                    except Exception:
                        await page.wait_for_timeout(self.wait_after_send_ms)

                    if idx == len(user_turns) - 1:
                        await page.wait_for_timeout(300)

                replies = page.locator(self.reply_selector)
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
