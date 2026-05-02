"""
DealAnalysis dataclass.

Aggregates a Listing, its MarketEstimate, and all derived financial
metrics into a single result object that flows through alerts and the UI.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .listing import Listing
    from .market_estimate import MarketEstimate


class RiskLevel(str, Enum):
    """Overall risk classification for a deal."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class Recommendation(str, Enum):
    """Top-level recommendation for the buyer."""

    BUY = "buy"
    CONSIDER = "consider"
    AVOID = "avoid"


@dataclass
class DealAnalysis:
    """
    Complete analysis of a resale arbitrage opportunity.

    Attributes
    ----------
    listing:
        The source listing being evaluated.
    market_estimate:
        Statistical market-value estimate for the item.
    deal_score:
        Composite score 0–100 (higher is better).
    gross_profit:
        ``estimated_resale - purchase_price`` before any fees.
    net_profit:
        Profit after all costs (fees, shipping, travel, refurb).
    roi_percent:
        ``net_profit / total_cost * 100``.
    total_cost:
        Sum of purchase price and all additional costs.
    purchase_price:
        Effective purchase price (listing.price + any collection cost).
    estimated_resale:
        Projected resale price (typically market_estimate.estimated_price).
    confidence:
        Overall confidence in the analysis (0–1).
    risk_level:
        High-level risk classification.
    recommendation:
        Buyer recommendation.
    risk_flags:
        Human-readable list of identified risk factors.
    cost_breakdown:
        Itemised cost dictionary (keys: purchase, ebay_fee,
        payment_fee, shipping, travel, refurb).
    """

    listing: "Listing"
    market_estimate: "MarketEstimate"

    deal_score: float = 0.0
    gross_profit: float = 0.0
    net_profit: float = 0.0
    roi_percent: float = 0.0
    total_cost: float = 0.0
    purchase_price: float = 0.0
    estimated_resale: float = 0.0
    confidence: float = 0.0
    risk_level: RiskLevel = RiskLevel.HIGH
    recommendation: Recommendation = Recommendation.AVOID
    risk_flags: list[str] = field(default_factory=list)
    cost_breakdown: dict = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.deal_score = max(0.0, min(100.0, self.deal_score))
        self.confidence = max(0.0, min(1.0, self.confidence))

    @property
    def profit_margin_percent(self) -> float:
        """Net profit as a percentage of the estimated resale price."""
        if self.estimated_resale <= 0:
            return 0.0
        return (self.net_profit / self.estimated_resale) * 100

    def to_dict(self) -> dict:
        """Return a JSON-serialisable dictionary representation."""
        return {
            "id": self.listing.id,
            "title": self.listing.title,
            "source": self.listing.source.value,
            "url": self.listing.url,
            "price": self.listing.price,
            "location": self.listing.location,
            "condition": self.listing.condition.value,
            "estimated_resale": round(self.estimated_resale, 2),
            "gross_profit": round(self.gross_profit, 2),
            "net_profit": round(self.net_profit, 2),
            "roi_percent": round(self.roi_percent, 2),
            "total_cost": round(self.total_cost, 2),
            "deal_score": round(self.deal_score, 1),
            "confidence": round(self.confidence, 3),
            "risk_level": self.risk_level.value,
            "recommendation": self.recommendation.value,
            "risk_flags": self.risk_flags,
            "cost_breakdown": self.cost_breakdown,
            "market_num_sales": self.market_estimate.num_sales,
            "market_confidence": round(self.market_estimate.confidence_score, 3),
        }

    def __str__(self) -> str:  # pragma: no cover
        return (
            f"DealAnalysis({self.listing.title!r}, "
            f"score={self.deal_score:.1f}, "
            f"net=£{self.net_profit:.2f}, "
            f"roi={self.roi_percent:.1f}%, "
            f"rec={self.recommendation.value})"
        )
