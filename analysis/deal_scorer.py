"""
Deal scorer.

Produces a single 0–100 composite score for an arbitrage opportunity by
weighting profit margin, ROI, liquidity, risk, and confidence.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from models.listing import Listing
    from models.market_estimate import MarketEstimate

logger = logging.getLogger(__name__)

# Component weights (must sum to 1.0)
WEIGHT_PROFIT_MARGIN = 0.30
WEIGHT_ROI = 0.20
WEIGHT_LIQUIDITY = 0.20
WEIGHT_RISK = 0.20
WEIGHT_CONFIDENCE = 0.10

# Normalisation caps — values beyond these caps yield a full 100 component score
MAX_PROFIT_MARGIN_PCT = 50.0   # 50 % profit margin → component = 100
MAX_ROI_PCT = 100.0            # 100 % ROI → component = 100


def _clamp(value: float, lo: float = 0.0, hi: float = 100.0) -> float:
    """Clamp *value* to [lo, hi]."""
    return max(lo, min(hi, value))


def _normalise(value: float, cap: float) -> float:
    """
    Linearly normalise *value* to a 0–100 score using *cap* as the maximum.
    """
    if cap <= 0:
        return 0.0
    return _clamp((value / cap) * 100)


class DealScorer:
    """
    Scores arbitrage deals on a 0–100 scale.

    Weights
    -------
    - Profit margin (net profit as % of resale price): 30 %
    - ROI (return on total cost):                      20 %
    - Liquidity (how fast the item sells):             20 %
    - Risk (inverse of risk score):                    20 %
    - Confidence (market estimate confidence):         10 %
    """

    def score(
        self,
        listing: "Listing",
        market_estimate: "MarketEstimate",
        profit_info: dict,
        risk_info: dict,
    ) -> float:
        """
        Calculate a composite deal score.

        Parameters
        ----------
        listing:
            The listing being scored.
        market_estimate:
            Market-value estimate with liquidity and confidence scores.
        profit_info:
            Output dict from :meth:`~analysis.profit_calculator.ProfitCalculator.calculate`.
        risk_info:
            Output dict from :meth:`~analysis.risk_analyser.RiskAnalyser.analyse`.

        Returns
        -------
        float
            Deal score in range [0, 100].
        """
        # --- Profit margin component ---
        resale = profit_info.get("estimated_resale", 0.0)
        net = profit_info.get("net_profit", 0.0)
        if resale > 0:
            profit_margin_pct = (net / resale) * 100
        else:
            profit_margin_pct = 0.0
        profit_component = _normalise(profit_margin_pct, MAX_PROFIT_MARGIN_PCT)

        # --- ROI component ---
        roi = profit_info.get("roi_percent", 0.0)
        roi_component = _normalise(roi, MAX_ROI_PCT)

        # --- Liquidity component ---
        liquidity_component = _clamp(market_estimate.liquidity_score * 100)

        # --- Risk component (inverse — lower risk → higher score) ---
        risk_score = float(risk_info.get("risk_score", 1.0))
        risk_component = _clamp((1.0 - risk_score) * 100)

        # --- Confidence component ---
        confidence_component = _clamp(market_estimate.confidence_score * 100)

        # --- Composite ---
        composite = (
            profit_component * WEIGHT_PROFIT_MARGIN
            + roi_component * WEIGHT_ROI
            + liquidity_component * WEIGHT_LIQUIDITY
            + risk_component * WEIGHT_RISK
            + confidence_component * WEIGHT_CONFIDENCE
        )

        final_score = _clamp(composite)

        logger.debug(
            "Score for '%s': pm=%.1f roi=%.1f liq=%.1f risk=%.1f conf=%.1f → %.1f",
            listing.title[:40],
            profit_component,
            roi_component,
            liquidity_component,
            risk_component,
            confidence_component,
            final_score,
        )

        return round(final_score, 1)
