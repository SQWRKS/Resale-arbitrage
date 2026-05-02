"""
MarketEstimate dataclass.

Holds the statistical summary produced by the market-value estimation
engine after querying eBay sold-listing data.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class MarketEstimate:
    """
    Statistical summary of what an item sells for on the resale market.

    Attributes
    ----------
    estimated_price:
        Best single-number estimate (typically the median after outlier removal).
    low_estimate:
        Lower bound of the typical selling range (25th percentile).
    high_estimate:
        Upper bound of the typical selling range (75th percentile).
    median_price:
        Median of observed sold prices.
    mean_price:
        Arithmetic mean of observed sold prices.
    std_dev:
        Standard deviation of observed sold prices.
    min_price:
        Lowest observed sold price (after outlier removal).
    max_price:
        Highest observed sold price (after outlier removal).
    num_sales:
        Number of sold listings used in the calculation.
    confidence_score:
        Confidence in the estimate, 0–1.  Driven by sample size:
        n ≥ 30 → 1.0, n ≥ 10 → 0.7, n ≥ 5 → 0.4, n < 5 → 0.1.
    liquidity_score:
        How fast the item sells, 0–1.  Derived from sales-per-week.
    keywords:
        The search keywords used to generate this estimate.
    """

    estimated_price: float
    low_estimate: float
    high_estimate: float
    median_price: float
    mean_price: float
    std_dev: float
    min_price: float
    max_price: float
    num_sales: int
    confidence_score: float  # 0–1
    liquidity_score: float  # 0–1
    keywords: str = ""

    def __post_init__(self) -> None:
        """Clamp score fields to valid range."""
        self.confidence_score = max(0.0, min(1.0, self.confidence_score))
        self.liquidity_score = max(0.0, min(1.0, self.liquidity_score))

    @property
    def spread_percent(self) -> float:
        """Relative spread between low and high estimate as a percentage."""
        if self.estimated_price <= 0:
            return 0.0
        return ((self.high_estimate - self.low_estimate) / self.estimated_price) * 100

    def __str__(self) -> str:  # pragma: no cover
        return (
            f"MarketEstimate(est=£{self.estimated_price:.2f}, "
            f"range=[£{self.low_estimate:.2f}–£{self.high_estimate:.2f}], "
            f"n={self.num_sales}, conf={self.confidence_score:.2f})"
        )

    @classmethod
    def null(cls, keywords: str = "") -> "MarketEstimate":
        """Return a zero-confidence placeholder estimate."""
        return cls(
            estimated_price=0.0,
            low_estimate=0.0,
            high_estimate=0.0,
            median_price=0.0,
            mean_price=0.0,
            std_dev=0.0,
            min_price=0.0,
            max_price=0.0,
            num_sales=0,
            confidence_score=0.0,
            liquidity_score=0.0,
            keywords=keywords,
        )
