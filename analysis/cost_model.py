"""
Cost model for UK eBay resale arbitrage.

Calculates all costs involved in buying a second-hand item and reselling
it on eBay UK, including platform fees, payment processing, shipping, and
travel expenses.
"""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

# Default eBay UK final value fee tiers (simplified flat rate per spec)
DEFAULT_EBAY_FEE_PERCENT = 13.0
DEFAULT_PAYMENT_FEE_PERCENT = 2.9
DEFAULT_TRAVEL_COST_PER_MILE = 0.30  # HMRC advisory rate

# Estimated outbound shipping costs by broad category (£)
SHIPPING_BY_CATEGORY: dict[str, float] = {
    "electronics": 8.0,
    "phones": 5.0,
    "clothing": 4.0,
    "shoes": 4.0,
    "books": 3.0,
    "music": 3.0,
    "furniture": 30.0,
    "garden": 15.0,
    "toys": 6.0,
    "sports": 8.0,
    "default": 10.0,
}


class CostModel:
    """
    Computes the full cost breakdown for a resale arbitrage transaction.

    Parameters
    ----------
    ebay_fee_percent:
        eBay final value fee as a percentage of sale price (default 13 %).
    payment_fee_percent:
        Payment processor fee as a percentage of sale price (default 2.9 %).
    travel_cost_per_mile:
        Mileage cost in GBP per mile (default £0.30 per HMRC advisory rate).
    """

    def __init__(
        self,
        ebay_fee_percent: float = DEFAULT_EBAY_FEE_PERCENT,
        payment_fee_percent: float = DEFAULT_PAYMENT_FEE_PERCENT,
        travel_cost_per_mile: float = DEFAULT_TRAVEL_COST_PER_MILE,
    ) -> None:
        self.ebay_fee_percent = ebay_fee_percent
        self.payment_fee_percent = payment_fee_percent
        self.travel_cost_per_mile = travel_cost_per_mile

    def calculate(
        self,
        purchase_price: float,
        resale_price: float,
        distance_miles: float = 0.0,
        category: str = "default",
        refurb_cost: float = 0.0,
        buyer_pays_shipping: bool = False,
    ) -> dict:
        """
        Compute a full itemised cost breakdown for one resale transaction.

        Parameters
        ----------
        purchase_price:
            What you pay for the item (£).
        resale_price:
            The price at which you expect to sell on eBay (£).
        distance_miles:
            Round-trip distance to collect the item (miles).
        category:
            Broad item category (used for shipping estimate lookup).
        refurb_cost:
            Estimated refurbishment / repair cost (£).
        buyer_pays_shipping:
            If ``True``, outbound shipping is charged to the buyer and not
            counted as a seller cost.

        Returns
        -------
        dict
            Keys: ``purchase``, ``ebay_fee``, ``payment_fee``, ``shipping``,
            ``travel``, ``refurb``, ``total_cost``.
        """
        ebay_fee = resale_price * (self.ebay_fee_percent / 100)
        payment_fee = resale_price * (self.payment_fee_percent / 100)

        shipping = 0.0 if buyer_pays_shipping else self._shipping_estimate(category)
        travel = distance_miles * self.travel_cost_per_mile

        total_cost = purchase_price + ebay_fee + payment_fee + shipping + travel + refurb_cost

        return {
            "purchase": round(purchase_price, 2),
            "ebay_fee": round(ebay_fee, 2),
            "payment_fee": round(payment_fee, 2),
            "shipping": round(shipping, 2),
            "travel": round(travel, 2),
            "refurb": round(refurb_cost, 2),
            "total_cost": round(total_cost, 2),
        }

    def gross_profit(self, resale_price: float, purchase_price: float) -> float:
        """Gross profit before fees."""
        return round(resale_price - purchase_price, 2)

    def net_profit(self, resale_price: float, cost_breakdown: dict) -> float:
        """Net profit after all costs."""
        return round(resale_price - cost_breakdown["total_cost"], 2)

    def roi_percent(self, net_profit: float, total_cost: float) -> float:
        """Return on investment as a percentage of total cost."""
        if total_cost <= 0:
            return 0.0
        return round((net_profit / total_cost) * 100, 2)

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _shipping_estimate(self, category: str) -> float:
        """Look up the estimated outbound shipping cost for *category*."""
        normalised = (category or "default").lower().strip()
        # Try exact match first, then prefix match
        if normalised in SHIPPING_BY_CATEGORY:
            return SHIPPING_BY_CATEGORY[normalised]
        for key, cost in SHIPPING_BY_CATEGORY.items():
            if key != "default" and key in normalised:
                return cost
        return SHIPPING_BY_CATEGORY["default"]
