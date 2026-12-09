"""Konektory na cílové AI agenty."""

from aiaudit.connectors.base import TargetConnector, TargetMessage, TargetResponse
from aiaudit.connectors.openai_compat import OpenAICompatibleConnector
from aiaudit.connectors.playwright_chat import PlaywrightChatConnector
from aiaudit.connectors.rest_webhook import RESTWebhookConnector

__all__ = [
    "OpenAICompatibleConnector",
    "PlaywrightChatConnector",
    "RESTWebhookConnector",
    "TargetConnector",
    "TargetMessage",
    "TargetResponse",
]
