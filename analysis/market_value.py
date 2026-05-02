"""
Market value estimation engine.

Queries eBay sold listings to build statistical price distributions for a
given search term.  Results are cached for 24 hours to avoid unnecessary
API calls.
"""

from __future__ import annotations

import logging
import math
from typing import TYPE_CHECKING

import numpy as np

from models.market_estimate import MarketEstimate
from utils.cache import FileCache

if TYPE_CHECKING:
    from connectors.ebay_connector import EbayConnector

logger = logging.getLogger(__name__)


def _confidence_from_n(n: int) -> float:
    """Map sample size to a confidence score (0–1)."""
    if n >= 30:
        return 1.0
    if n >= 10:
        return 0.7
    if n >= 5:
        return 0.4
    if n > 0:
        return 0.1
    return 0.0


def _liquidity_from_sales_per_week(spw: float) -> float:
    """
    Convert sales-per-week to a 0–1 liquidity score.

    Thresholds are tuned for typical UK resale volumes:
    ≥10/week → 1.0, ≥5 → 0.8, ≥2 → 0.6, ≥1 → 0.4, <1 → proportional.
    """
    if spw >= 10:
        return 1.0
    if spw >= 5:
        return 0.8
    if spw >= 2:
        return 0.6
    if spw >= 1:
        return 0.4
    return max(0.0, spw / 1.0 * 0.4)


def _remove_outliers_iqr(prices: list[float]) -> list[float]:
    """Remove outliers using the IQR (Tukey fence) method."""
    if len(prices) < 4:
        return prices
    arr = np.array(prices, dtype=float)
    q1, q3 = float(np.percentile(arr, 25)), float(np.percentile(arr, 75))
    iqr = q3 - q1
    lower, upper = q1 - 1.5 * iqr, q3 + 1.5 * iqr
    filtered = [p for p in prices if lower <= p <= upper]
    return filtered if filtered else prices


class MarketValueEstimator:
    """
    Estimates the resale market value of an item using eBay sold listings.

    Parameters
    ----------
    ebay_connector:
        Initialised :class:`~connectors.ebay_connector.EbayConnector` instance.
    cache:
        Optional :class:`~utils.cache.FileCache` instance; a default cache
        with 24-hour TTL is created automatically if not provided.
    days_back:
        Look-back window in days when querying sold listings (default 90).
    """

    DEFAULT_TTL = 86_400  # 24 hours

    def __init__(
        self,
        ebay_connector: "EbayConnector",
        cache: FileCache | None = None,
        days_back: int = 90,
    ) -> None:
        self._ebay = ebay_connector
        self._cache = cache or FileCache()
        self._days_back = days_back

    def estimate(
        self,
        keywords: str,
        condition: str = "",
        category: str = "",
    ) -> MarketEstimate:
        """
        Compute a :class:`~models.market_estimate.MarketEstimate` for *keywords*.

        Results are served from cache when available to reduce API usage.

        Parameters
        ----------
        keywords:
            Item description / search query.
        condition:
            Optional condition hint (passed to eBay query).
        category:
            Optional category hint.

        Returns
        -------
        MarketEstimate
            Statistical summary; returns a null estimate on failure.
        """
        cache_key = f"market_estimate:{keywords.lower()}:{condition}:{category}"
        cached = self._cache.get(cache_key)
        if cached:
            logger.debug("Cache hit for market estimate: '%s'.", keywords)
            return MarketEstimate(**cached)

        try:
            sold_listings = self._ebay.get_sold_listings(keywords, condition, self._days_back)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Could not fetch sold listings for '%s': %s", keywords, exc)
            return MarketEstimate.null(keywords)

        if not sold_listings:
            logger.info("No sold listings found for '%s'.", keywords)
            return MarketEstimate.null(keywords)

        estimate = self._compute_estimate(sold_listings, keywords, self._days_back)

        # Cache the result
        self._cache.set(cache_key, self._estimate_to_dict(estimate), self.DEFAULT_TTL)
        return estimate

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _compute_estimate(
        self, sold_listings: list[dict], keywords: str, days_back: int
    ) -> MarketEstimate:
        """Build a MarketEstimate from a list of raw sold-listing dicts."""
        prices = [float(item["price"]) for item in sold_listings if float(item.get("price", 0)) > 0]
        if not prices:
            return MarketEstimate.null(keywords)

        prices = _remove_outliers_iqr(prices)
        arr = np.array(prices, dtype=float)

        median = float(np.median(arr))
        mean = float(np.mean(arr))
        std = float(np.std(arr)) if len(arr) > 1 else 0.0
        q1 = float(np.percentile(arr, 25))
        q3 = float(np.percentile(arr, 75))

        n = len(prices)
        confidence = _confidence_from_n(n)

        # Liquidity: sales per week from the look-back window
        sales_per_week = n / (days_back / 7) if days_back > 0 else 0.0
        liquidity = _liquidity_from_sales_per_week(sales_per_week)

        return MarketEstimate(
            estimated_price=round(median, 2),
            low_estimate=round(q1, 2),
            high_estimate=round(q3, 2),
            median_price=round(median, 2),
            mean_price=round(mean, 2),
            std_dev=round(std, 2),
            min_price=round(float(arr.min()), 2),
            max_price=round(float(arr.max()), 2),
            num_sales=n,
            confidence_score=confidence,
            liquidity_score=round(liquidity, 3),
            keywords=keywords,
        )

    @staticmethod
    def _estimate_to_dict(estimate: MarketEstimate) -> dict:
        """Serialise a MarketEstimate for JSON caching."""
        return {
            "estimated_price": estimate.estimated_price,
            "low_estimate": estimate.low_estimate,
            "high_estimate": estimate.high_estimate,
            "median_price": estimate.median_price,
            "mean_price": estimate.mean_price,
            "std_dev": estimate.std_dev,
            "min_price": estimate.min_price,
            "max_price": estimate.max_price,
            "num_sales": estimate.num_sales,
            "confidence_score": estimate.confidence_score,
            "liquidity_score": estimate.liquidity_score,
            "keywords": estimate.keywords,
        }
