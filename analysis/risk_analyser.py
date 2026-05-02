"""
Risk analyser.

Flags potential risks in a listing (suspicious descriptions, anomalous
pricing, seller credibility issues) and produces a 0–1 risk score.
"""

from __future__ import annotations

import logging
import re
from typing import TYPE_CHECKING

from models.deal_analysis import RiskLevel

if TYPE_CHECKING:
    from models.listing import Listing
    from models.market_estimate import MarketEstimate

logger = logging.getLogger(__name__)

# Keywords in title or description that suggest a risky listing
SUSPICIOUS_KEYWORDS: frozenset[str] = frozenset(
    {
        "quick sale",
        "urgent",
        "as seen",
        "no returns",
        "broken",
        "spares",
        "spares or repair",
        "not working",
        "faulty",
        "damaged",
        "cracked",
        "collection only",
        "cash only",
        "no paypal",
        "sold as seen",
    }
)

# Minimum ratio of listing price to market estimate before flagging.
# A value of 0.40 means: flag if listing price < 40% of market estimate
# (i.e. more than 60% below market value).
PRICE_BELOW_MARKET_MIN_RATIO = 0.40


class RiskAnalyser:
    """
    Analyses the risk profile of a potential arbitrage deal.

    Risk scoring
    ------------
    Each flag adds a weight to the cumulative risk score.  Weights are
    designed so that a single minor flag doesn't push a deal to "high"
    risk on its own.

    Risk levels
    -----------
    - **low**:    risk_score < 0.30
    - **medium**: risk_score < 0.60
    - **high**:   risk_score ≥ 0.60
    """

    def analyse(
        self,
        listing: "Listing",
        market_estimate: "MarketEstimate",
    ) -> dict:
        """
        Perform a risk assessment on *listing*.

        Parameters
        ----------
        listing:
            The listing to assess.
        market_estimate:
            Current market-value estimate for context.

        Returns
        -------
        dict
            Keys: ``risk_score`` (0–1), ``risk_level`` (str),
            ``flags`` (list[str]).
        """
        flags: list[str] = []
        raw_score = 0.0

        combined_text = (listing.title + " " + listing.description).lower()

        # --- Flag: price suspiciously below market ---
        if market_estimate is not None and market_estimate.estimated_price > 0:
            ratio = listing.price / market_estimate.estimated_price
            if ratio < PRICE_BELOW_MARKET_MIN_RATIO:
                flags.append(
                    f"Price £{listing.price:.0f} is more than "
                    f"{(1 - PRICE_BELOW_MARKET_MIN_RATIO)*100:.0f}% below "
                    f"market estimate £{market_estimate.estimated_price:.0f}"
                )
                raw_score += 0.35

        # --- Flag: suspicious keywords ---
        found_keywords = [kw for kw in SUSPICIOUS_KEYWORDS if kw in combined_text]
        if found_keywords:
            flags.append(f"Suspicious keyword(s): {', '.join(found_keywords[:5])}")
            raw_score += min(0.25, len(found_keywords) * 0.08)

        # --- Flag: vague / very short description ---
        if len(listing.description.strip()) < 20:
            flags.append("Very short or missing description")
            raw_score += 0.10

        # --- Flag: no images ---
        if not listing.images:
            flags.append("No listing images provided")
            raw_score += 0.15

        # --- Flag: new or unrated seller ---
        if listing.seller_reviews_count == 0 and listing.seller_rating is None:
            flags.append("Seller has no feedback / reviews")
            raw_score += 0.10
        elif listing.seller_reviews_count < 5:
            flags.append(f"Seller has very few reviews ({listing.seller_reviews_count})")
            raw_score += 0.05

        # --- Flag: very low market confidence ---
        if market_estimate is not None and market_estimate.confidence_score < 0.2:
            flags.append(
                f"Low market data confidence (only {market_estimate.num_sales} sold "
                f"listings found)"
            )
            raw_score += 0.10

        # --- Flag: high price spread uncertainty ---
        if market_estimate is not None and market_estimate.spread_percent > 80:
            flags.append(
                f"Wide market price spread ({market_estimate.spread_percent:.0f}%) "
                "— actual resale value is uncertain"
            )
            raw_score += 0.05

        risk_score = min(1.0, raw_score)
        risk_level = self._classify_risk(risk_score)

        return {
            "risk_score": round(risk_score, 3),
            "risk_level": risk_level.value,
            "flags": flags,
        }

    @staticmethod
    def _classify_risk(risk_score: float) -> RiskLevel:
        """Map a numeric risk score to a :class:`~models.deal_analysis.RiskLevel`."""
        if risk_score < 0.30:
            return RiskLevel.LOW
        if risk_score < 0.60:
            return RiskLevel.MEDIUM
        return RiskLevel.HIGH
