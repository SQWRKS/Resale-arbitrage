"""
Telegram bot alert sender.

Posts a compact deal-summary message to a Telegram chat using the
Bot API ``sendMessage`` method with Markdown formatting.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import requests

if TYPE_CHECKING:
    from models.deal_analysis import DealAnalysis

logger = logging.getLogger(__name__)

TELEGRAM_API_URL = "https://api.telegram.org/bot{token}/sendMessage"

_REC_EMOJI = {"buy": "✅", "consider": "⚠️", "avoid": "❌"}
_RISK_EMOJI = {"low": "🟢", "medium": "🟡", "high": "🔴"}


def _format_message(deal: "DealAnalysis") -> str:
    """
    Build a compact Markdown message suitable for Telegram.

    Uses MarkdownV2 escaping rules — special characters are escaped.
    """
    rec_e = _REC_EMOJI.get(deal.recommendation.value, "")
    risk_e = _RISK_EMOJI.get(deal.risk_level.value, "")

    # Truncate title for compactness
    title = deal.listing.title[:60]

    lines = [
        f"{rec_e} *{_esc(title)}*",
        f"Score: *{deal.deal_score:.0f}/100* \\| {risk_e} Risk: {_esc(deal.risk_level.value.capitalize())}",
        "",
        f"💰 Asking: *£{deal.listing.price:.2f}* \\| Est\\. Resale: *£{deal.estimated_resale:.2f}*",
        f"📈 Net Profit: *£{deal.net_profit:.2f}* \\| ROI: *{deal.roi_percent:.1f}%*",
        f"📦 Condition: {_esc(deal.listing.condition.value)} \\| Source: {_esc(deal.listing.source.value)}",
        f"📍 Location: {_esc(deal.listing.location or 'Unknown')}",
    ]

    if deal.risk_flags:
        lines.append("")
        lines.append("⚠️ *Flags:*")
        for flag in deal.risk_flags[:3]:
            lines.append(f"  • {_esc(flag)}")

    if deal.listing.url:
        lines.append("")
        lines.append(f"[View Listing]({deal.listing.url})")

    return "\n".join(lines)


def _esc(text: str) -> str:
    """
    Escape special characters for Telegram MarkdownV2.

    Characters that must be escaped outside code/pre blocks:
    ``_ * [ ] ( ) ~ ` > # + - = | { } . !``
    """
    special = r"\_*[]()~`>#+-=|{}.!"
    return "".join(f"\\{c}" if c in special else c for c in str(text))


def send_telegram_alert(deal: "DealAnalysis", config: dict) -> bool:
    """
    Send a Telegram message for *deal*.

    Parameters
    ----------
    deal:
        The :class:`~models.deal_analysis.DealAnalysis` to report.
    config:
        The ``alerts.telegram`` section of the application config dict.

    Returns
    -------
    bool
        ``True`` if the message was delivered, ``False`` otherwise.
    """
    if not config.get("enabled", False):
        logger.debug("Telegram alerts disabled — skipping.")
        return False

    bot_token = config.get("bot_token", "")
    chat_id = config.get("chat_id", "")

    if not bot_token or not chat_id:
        logger.warning("Telegram config incomplete (bot_token or chat_id missing) — skipping.")
        return False

    message = _format_message(deal)
    url = TELEGRAM_API_URL.format(token=bot_token)

    try:
        response = requests.post(
            url,
            json={
                "chat_id": chat_id,
                "text": message,
                "parse_mode": "MarkdownV2",
                "disable_web_page_preview": False,
            },
            timeout=10,
        )
        response.raise_for_status()
        data = response.json()
        if not data.get("ok"):
            logger.warning("Telegram API returned error: %s", data.get("description", "unknown"))
            return False
        logger.info("Telegram alert sent for '%s'.", deal.listing.title[:40])
        return True
    except requests.RequestException as exc:
        logger.error("Failed to send Telegram alert: %s", exc)
        return False
