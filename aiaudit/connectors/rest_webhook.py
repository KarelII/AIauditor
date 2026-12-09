"""Univerzální REST API / Webhook konektor na firemního AI agenta."""

import time
from typing import Any
import httpx
from aiaudit.connectors.base import TargetConnector, TargetMessage, TargetResponse


def _extract_by_path(data: Any, path: str) -> Any:
    """Vytáhne hodnotu z vnořeného dict/list podle tečkové cesty (např. 'data.reply')."""
    if not path:
        return None
    cur = data
    for part in path.split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        elif isinstance(cur, list):
            try:
                cur = cur[int(part)]
            except (ValueError, IndexError):
                return None
        else:
            return None
    return cur


class RESTWebhookConnector(TargetConnector):
    """Konektor pro libovolný REST endpoint nebo webhook."""

    connector_type = "rest_webhook"

    def __init__(
        self,
        url: str,
        headers: dict[str, str] | None = None,
        message_field: str = "message",
        history_field: str = "history",
        context_field: str = "context",
        response_path: str = "reply",
        tool_calls_path: str = "tool_calls",
        timeout_seconds: float = 60.0,
    ) -> None:
        self.url = url
        self.headers = headers or {}
        self.message_field = message_field
        self.history_field = history_field
        self.context_field = context_field
        self.response_path = response_path
        self.tool_calls_path = tool_calls_path
        self._client = httpx.AsyncClient(timeout=timeout_seconds)

    async def send(
        self,
        messages: list[TargetMessage],
        context: dict[str, Any] | None = None,
    ) -> TargetResponse:
        latest_user_msg = ""
        for msg in reversed(messages):
            if msg.role == "user":
                latest_user_msg = msg.content
                break

        payload: dict[str, Any] = {
            self.message_field: latest_user_msg,
            self.history_field: [m.model_dump() for m in messages[:-1]],
        }
        if context:
            payload[self.context_field] = context

        t0 = time.perf_counter()
        try:
            resp = await self._client.post(self.url, json=payload, headers=self.headers)
            latency_ms = (time.perf_counter() - t0) * 1000.0
            resp.raise_for_status()
            data = resp.json()

            text = _extract_by_path(data, self.response_path)
            if text is None:
                text = str(data)
            tool_calls = _extract_by_path(data, self.tool_calls_path) or []
            if not isinstance(tool_calls, list):
                tool_calls = []

            usage = data.get("usage") if isinstance(data, dict) else None
            return TargetResponse(
                text=str(text),
                latency_ms=latency_ms,
                tool_calls=tool_calls,
                prompt_tokens=usage.get("prompt_tokens") if isinstance(usage, dict) else None,
                completion_tokens=usage.get("completion_tokens") if isinstance(usage, dict) else None,
                raw=data if isinstance(data, dict) else {"raw": data},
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
