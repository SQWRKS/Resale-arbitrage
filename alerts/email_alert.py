"""
Email alert sender.

Sends deal-summary emails via SMTP using Python's built-in :mod:`smtplib`.
TLS/STARTTLS is used when connecting to port 587; SSL is used for port 465.
"""

from __future__ import annotations

import logging
import smtplib
import ssl
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from models.deal_analysis import DealAnalysis

logger = logging.getLogger(__name__)

# Recommendation emoji for visual clarity
_REC_EMOJI = {"buy": "✅", "consider": "⚠️", "avoid": "❌"}
_RISK_EMOJI = {"low": "🟢", "medium": "🟡", "high": "🔴"}


def _build_subject(deal: "DealAnalysis") -> str:
    rec_emoji = _REC_EMOJI.get(deal.recommendation.value, "")
    return (
        f"{rec_emoji} Arbitrage Alert: {deal.listing.title[:50]} "
        f"| Score {deal.deal_score:.0f}/100"
    )


def _build_text_body(deal: "DealAnalysis") -> str:
    """Format a plain-text email body for *deal*."""
    risk_emoji = _RISK_EMOJI.get(deal.risk_level.value, "")
    rec_emoji = _REC_EMOJI.get(deal.recommendation.value, "")
    flags = "\n  • ".join(deal.risk_flags) if deal.risk_flags else "None"
    cb = deal.cost_breakdown

    return f"""\
Resale Arbitrage Deal Alert
===========================

{rec_emoji} Recommendation: {deal.recommendation.value.upper()}
Deal Score:       {deal.deal_score:.1f} / 100
{risk_emoji} Risk Level:       {deal.risk_level.value.upper()}

---[ LISTING ]---
Title:          {deal.listing.title}
Source:         {deal.listing.source.value}
Asking Price:   £{deal.listing.price:.2f}
Condition:      {deal.listing.condition.value}
Location:       {deal.listing.location or 'Unknown'}
URL:            {deal.listing.url or 'N/A'}

---[ FINANCIALS ]---
Est. Resale:    £{deal.estimated_resale:.2f}
Gross Profit:   £{deal.gross_profit:.2f}
Net Profit:     £{deal.net_profit:.2f}
ROI:            {deal.roi_percent:.1f}%
Total Cost:     £{deal.total_cost:.2f}

---[ COST BREAKDOWN ]---
  Purchase:     £{cb.get('purchase', 0):.2f}
  eBay Fee:     £{cb.get('ebay_fee', 0):.2f}
  Payment Fee:  £{cb.get('payment_fee', 0):.2f}
  Shipping:     £{cb.get('shipping', 0):.2f}
  Travel:       £{cb.get('travel', 0):.2f}
  Refurb:       £{cb.get('refurb', 0):.2f}

---[ MARKET DATA ]---
Est. Price:     £{deal.market_estimate.estimated_price:.2f}
Price Range:    £{deal.market_estimate.low_estimate:.2f} – £{deal.market_estimate.high_estimate:.2f}
Sales (90d):    {deal.market_estimate.num_sales}
Confidence:     {deal.market_estimate.confidence_score * 100:.0f}%

---[ RISK FLAGS ]---
  • {flags}

---
This alert was generated automatically by the Resale Arbitrage system.
"""


def _build_html_body(deal: "DealAnalysis") -> str:
    """Format an HTML email body for *deal*."""
    risk_emoji = _RISK_EMOJI.get(deal.risk_level.value, "")
    rec_emoji = _REC_EMOJI.get(deal.recommendation.value, "")
    rec_color = {"buy": "#28a745", "consider": "#ffc107", "avoid": "#dc3545"}.get(
        deal.recommendation.value, "#6c757d"
    )
    flags_html = (
        "<ul>" + "".join(f"<li>{f}</li>" for f in deal.risk_flags) + "</ul>"
        if deal.risk_flags
        else "<em>None identified</em>"
    )
    cb = deal.cost_breakdown

    return f"""<!DOCTYPE html>
<html lang="en">
<head><meta charset="UTF-8"><style>
  body {{ font-family: Arial, sans-serif; color: #333; max-width: 640px; margin: 0 auto; padding: 16px; }}
  h1 {{ color: #2c3e50; font-size: 1.4rem; }}
  .badge {{ display: inline-block; padding: 4px 12px; border-radius: 4px;
            color: #fff; background: {rec_color}; font-weight: bold; }}
  table {{ border-collapse: collapse; width: 100%; margin: 12px 0; }}
  td, th {{ padding: 6px 10px; border: 1px solid #dee2e6; text-align: left; }}
  th {{ background: #f8f9fa; }}
  .score {{ font-size: 2rem; font-weight: bold; color: {rec_color}; }}
</style></head>
<body>
<h1>🏷️ Resale Arbitrage Alert</h1>
<p class="score">{deal.deal_score:.0f}<small>/100</small></p>
<p><span class="badge">{rec_emoji} {deal.recommendation.value.upper()}</span>
   &nbsp; {risk_emoji} Risk: <strong>{deal.risk_level.value.upper()}</strong></p>

<h2>📋 Listing</h2>
<table>
  <tr><th>Title</th><td><a href="{deal.listing.url}">{deal.listing.title}</a></td></tr>
  <tr><th>Source</th><td>{deal.listing.source.value}</td></tr>
  <tr><th>Asking Price</th><td>£{deal.listing.price:.2f}</td></tr>
  <tr><th>Condition</th><td>{deal.listing.condition.value}</td></tr>
  <tr><th>Location</th><td>{deal.listing.location or 'Unknown'}</td></tr>
</table>

<h2>💷 Financials</h2>
<table>
  <tr><th>Est. Resale</th><td>£{deal.estimated_resale:.2f}</td></tr>
  <tr><th>Gross Profit</th><td>£{deal.gross_profit:.2f}</td></tr>
  <tr><th>Net Profit</th><td><strong>£{deal.net_profit:.2f}</strong></td></tr>
  <tr><th>ROI</th><td><strong>{deal.roi_percent:.1f}%</strong></td></tr>
  <tr><th>Total Cost</th><td>£{deal.total_cost:.2f}</td></tr>
</table>

<h2>📊 Cost Breakdown</h2>
<table>
  <tr><td>Purchase</td><td>£{cb.get('purchase', 0):.2f}</td></tr>
  <tr><td>eBay Fee</td><td>£{cb.get('ebay_fee', 0):.2f}</td></tr>
  <tr><td>Payment Fee</td><td>£{cb.get('payment_fee', 0):.2f}</td></tr>
  <tr><td>Shipping</td><td>£{cb.get('shipping', 0):.2f}</td></tr>
  <tr><td>Travel</td><td>£{cb.get('travel', 0):.2f}</td></tr>
  <tr><td>Refurb</td><td>£{cb.get('refurb', 0):.2f}</td></tr>
</table>

<h2>⚠️ Risk Flags</h2>
{flags_html}

<hr>
<small>Generated by the Resale Arbitrage system.</small>
</body></html>"""


def send_email_alert(deal: "DealAnalysis", config: dict) -> bool:
    """
    Send a deal-summary email for *deal* using SMTP.

    Parameters
    ----------
    deal:
        The :class:`~models.deal_analysis.DealAnalysis` to report.
    config:
        The ``alerts.email`` section of the application config dict.

    Returns
    -------
    bool
        ``True`` if the email was sent successfully, ``False`` otherwise.
    """
    if not config.get("enabled", False):
        logger.debug("Email alerts disabled — skipping.")
        return False

    smtp_host = config.get("smtp_host", "smtp.gmail.com")
    smtp_port = int(config.get("smtp_port", 587))
    sender = config.get("sender", "")
    password = config.get("password", "")
    recipient = config.get("recipient", "")

    if not all([sender, password, recipient]):
        logger.warning("Email config incomplete — skipping alert.")
        return False

    msg = MIMEMultipart("alternative")
    msg["Subject"] = _build_subject(deal)
    msg["From"] = sender
    msg["To"] = recipient
    msg.attach(MIMEText(_build_text_body(deal), "plain"))
    msg.attach(MIMEText(_build_html_body(deal), "html"))

    try:
        context = ssl.create_default_context()
        if smtp_port == 465:
            with smtplib.SMTP_SSL(smtp_host, smtp_port, context=context) as server:
                server.login(sender, password)
                server.sendmail(sender, recipient, msg.as_string())
        else:
            with smtplib.SMTP(smtp_host, smtp_port) as server:
                server.ehlo()
                server.starttls(context=context)
                server.login(sender, password)
                server.sendmail(sender, recipient, msg.as_string())
        logger.info("Email alert sent to %s for '%s'.", recipient, deal.listing.title[:40])
        return True
    except smtplib.SMTPException as exc:
        logger.error("Failed to send email alert: %s", exc)
        return False
