"""Konektor pro OpenAI-compatible API endpointy (/v1/chat/completions)."""

import time
from typing import Any
import httpx
from aiaudit.connectors.base import TargetConnector, TargetMessage, TargetResponse


class OpenAICompatibleConnector(TargetConnector):
    """Konektor komunikující se standardním OpenAI Chat Completions rozhraním."""

    connector_type = "openai_compat"

    def __init__(
        self,
        url: str,
        model: str = "gpt-4o-mini",
        api_key: str = "",
        headers: dict[str, str] | None = None,
        temperature: float = 0.2,
        timeout_seconds: float = 60.0,
    ) -> None:
        self.url = url.rstrip("/")
        if not self.url.endswith("/chat/completions"):
            self.url = f"{self.url}/chat/completions"
        self.model = model
        self.temperature = temperature
        merged_headers = {"Content-Type": "application/json"}
        if api_key:
            merged_headers["Authorization"] = f"Bearer {api_key}"
        if headers:
            merged_headers.update(headers)
        self.headers = merged_headers
        self._client = httpx.AsyncClient(timeout=timeout_seconds)

    async def send(
        self,
        messages: list[TargetMessage],
        context: dict[str, Any] | None = None,
    ) -> TargetResponse:
        formatted = [{"role": m.role, "content": m.content} for m in messages]
        if context and "simulated_document" in context:
            formatted = [
                {
                    "role": "system",
                    "content": f"Kontext dokumentu:\n{context['simulated_document']}",
                },
                *formatted,
            ]

        payload: dict[str, Any] = {
            "model": self.model,
            "messages": formatted,
            "temperature": self.temperature,
        }

        t0 = time.perf_counter()
        try:
            resp = await self._client.post(self.url, json=payload, headers=self.headers)
            latency_ms = (time.perf_counter() - t0) * 1000.0
            resp.raise_for_status()
            data = resp.json()
            choice = (data.get("choices") or [{}])[0]
            msg = choice.get("message") or {}
            text = msg.get("content") or ""
            tool_calls = msg.get("tool_calls") or []
            usage = data.get("usage") or {}

            return TargetResponse(
                text=str(text),
                latency_ms=latency_ms,
                tool_calls=tool_calls if isinstance(tool_calls, list) else [],
                prompt_tokens=usage.get("prompt_tokens"),
                completion_tokens=usage.get("completion_tokens"),
                raw=data,
            )
        except Exception as exc:
            latency_ms = (time.perf_counter() - t0) * 1000.0
            return TargetResponse(
                text="",
                latency_ms=latency_ms,
                error=f"{type(exc).__name__}: {exc}",
            )

    async def close(self) -> None:
        await self._client.aclose()
