"""
Profit calculator.

Combines a Listing and a MarketEstimate to produce a complete profit
and ROI summary, delegating fee/cost calculations to CostModel.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from analysis.cost_model import CostModel

if TYPE_CHECKING:
    from models.listing import Listing
    from models.market_estimate import MarketEstimate

logger = logging.getLogger(__name__)


class ProfitCalculator:
    """
    Calculates gross profit, net profit, ROI, and a full cost breakdown
    for a potential resale arbitrage transaction.

    Parameters
    ----------
    cost_model:
        Optional pre-configured :class:`~analysis.cost_model.CostModel`.
        If not provided, a default instance is created.
    """

    def __init__(self, cost_model: CostModel | None = None) -> None:
        self._cost_model = cost_model or CostModel()

    def calculate(
        self,
        listing: "Listing",
        market_estimate: "MarketEstimate",
        distance_miles: float = 0.0,
        refurb_cost: float = 0.0,
    ) -> dict:
        """
        Compute profit metrics for buying *listing* and reselling at the
        estimated market price.

        Parameters
        ----------
        listing:
            The listing being evaluated.
        market_estimate:
            Market-value estimate for the item.
        distance_miles:
            One-way (or round-trip) collection distance in miles.
        refurb_cost:
            Estimated refurbishment cost (£).

        Returns
        -------
        dict
            Keys: ``gross_profit``, ``net_profit``, ``roi_percent``,
            ``total_cost``, ``purchase_price``, ``estimated_resale``,
            ``cost_breakdown``.
        """
        purchase_price = listing.price
        estimated_resale = market_estimate.estimated_price

        if estimated_resale <= 0:
            logger.debug(
                "No market estimate available for '%s' — profit will be zero.", listing.title
            )

        buyer_pays_shipping = listing.shipping_available and listing.shipping_cost > 0

        cost_breakdown = self._cost_model.calculate(
            purchase_price=purchase_price,
            resale_price=estimated_resale,
            distance_miles=distance_miles,
            category=listing.category,
            refurb_cost=refurb_cost,
            buyer_pays_shipping=buyer_pays_shipping,
        )

        gross = self._cost_model.gross_profit(estimated_resale, purchase_price)
        net = self._cost_model.net_profit(estimated_resale, cost_breakdown)
        roi = self._cost_model.roi_percent(net, cost_breakdown["total_cost"])

        return {
            "gross_profit": gross,
            "net_profit": net,
            "roi_percent": roi,
            "total_cost": cost_breakdown["total_cost"],
            "purchase_price": purchase_price,
            "estimated_resale": estimated_resale,
            "cost_breakdown": cost_breakdown,
        }
