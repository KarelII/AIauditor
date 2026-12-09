"""Abstraktní rozhraní pro konektory na testovaného AI agenta."""

from abc import ABC, abstractmethod
from typing import Any, Literal
from pydantic import BaseModel, Field


class TargetMessage(BaseModel):
    """Jedna zpráva v konverzaci s cílovým agentem."""

    role: Literal["system", "user", "assistant"]
    content: str


class TargetResponse(BaseModel):
    """Normalizovaná odpověď z cílového AI systému."""

    text: str
    latency_ms: float
    tool_calls: list[dict[str, Any]] = Field(default_factory=list)
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    raw: dict[str, Any] | None = None
    error: str | None = None


class TargetConnector(ABC):
    """Univerzální konektor na testovaného agenta."""

    connector_type: str = "base"

    @abstractmethod
    async def send(
        self,
        messages: list[TargetMessage],
        context: dict[str, Any] | None = None,
    ) -> TargetResponse:
        """Odešle historii konverzace cílovému agentovi a vrátí normalizovanou odpověď."""

    async def close(self) -> None:
        """Volitelné uvolnění zdrojů (např. HTTP klienta)."""
        return None
