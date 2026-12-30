"""Notifikační modul pro upozornění na regrese do Slacku a Microsoft Teams."""

from aiaudit.notifications.notifier import (
    RegressionSummary,
    build_email_message,
    build_slack_payload,
    build_teams_payload,
    detect_regression,
    notify_if_regression,
    send_email_notification,
    send_webhook_notifications,
)

__all__ = [
    "RegressionSummary",
    "build_email_message",
    "build_slack_payload",
    "build_teams_payload",
    "detect_regression",
    "notify_if_regression",
    "send_email_notification",
    "send_webhook_notifications",
]
