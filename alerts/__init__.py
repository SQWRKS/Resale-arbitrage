"""Alerts package — email and Telegram notifications."""

from .email_alert import send_email_alert
from .telegram_alert import send_telegram_alert

__all__ = ["send_email_alert", "send_telegram_alert"]
