"""
Unified Listing dataclass and related enumerations.

All marketplace sources (eBay, Facebook, Gumtree, Vinted, Shpock) are
normalised into this single model before any analysis is performed.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Optional


class Condition(str, Enum):
    """Physical condition of a listed item."""

    NEW = "new"
    LIKE_NEW = "like_new"
    GOOD = "good"
    FAIR = "fair"
    POOR = "poor"
    UNKNOWN = "unknown"

    @classmethod
    def from_string(cls, value: str) -> "Condition":
        """Attempt to parse a free-text condition string into an enum value."""
        if not value:
            return cls.UNKNOWN
        normalised = value.lower().replace(" ", "_").replace("-", "_")
        mapping = {
            "new": cls.NEW,
            "brand_new": cls.NEW,
            "like_new": cls.LIKE_NEW,
            "nearly_new": cls.LIKE_NEW,
            "very_good": cls.LIKE_NEW,
            "good": cls.GOOD,
            "used": cls.GOOD,
            "fair": cls.FAIR,
            "acceptable": cls.FAIR,
            "poor": cls.POOR,
            "for_parts": cls.POOR,
            "spares_or_repair": cls.POOR,
        }
        for key, condition in mapping.items():
            if key in normalised:
                return condition
        return cls.UNKNOWN


class Source(str, Enum):
    """Marketplace source of a listing."""

    EBAY = "ebay"
    FACEBOOK = "facebook"
    GUMTREE = "gumtree"
    VINTED = "vinted"
    SHPOCK = "shpock"


@dataclass
class Listing:
    """
    Normalised representation of a marketplace listing.

    Attributes
    ----------
    id:
        Unique internal identifier (auto-generated UUID if not supplied).
    title:
        Listing headline as shown on the marketplace.
    description:
        Full description text; may be empty.
    price:
        Asking price in ``currency`` units.
    currency:
        ISO 4217 currency code (defaults to ``GBP``).
    location:
        Human-readable location string (e.g. ``"Manchester, UK"``).
    postcode:
        UK postcode of the item, if available.
    latitude / longitude:
        Geocoded coordinates; ``None`` until resolved.
    condition:
        Item condition enum value.
    category:
        Free-text category label (e.g. ``"Electronics"``, ``"Clothing"``).
    images:
        List of image URLs attached to the listing.
    source:
        Originating marketplace.
    url:
        Direct URL to the listing page.
    seller_name:
        Display name of the seller.
    seller_rating:
        Seller feedback score or star rating (platform-dependent scale).
    seller_reviews_count:
        Total number of reviews/feedback entries for the seller.
    posted_date:
        When the listing was first posted; ``None`` if unknown.
    shipping_available:
        Whether the seller offers postal shipping.
    shipping_cost:
        Quoted shipping cost in ``currency``; ``0.0`` if free / unknown.
    """

    title: str
    price: float
    source: Source

    # Optional identifiers
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    description: str = ""
    currency: str = "GBP"

    # Location
    location: str = ""
    postcode: str = ""
    latitude: Optional[float] = None
    longitude: Optional[float] = None

    # Item metadata
    condition: Condition = Condition.UNKNOWN
    category: str = ""
    images: list[str] = field(default_factory=list)

    # Listing URL
    url: str = ""

    # Seller info
    seller_name: str = ""
    seller_rating: Optional[float] = None
    seller_reviews_count: int = 0

    # Timing & shipping
    posted_date: Optional[datetime] = None
    shipping_available: bool = False
    shipping_cost: float = 0.0

    def __post_init__(self) -> None:
        """Validate and coerce field types after construction."""
        if not isinstance(self.price, (int, float)):
            raise TypeError(f"price must be numeric, got {type(self.price)}")
        self.price = float(self.price)
        if self.price < 0:
            raise ValueError(f"price must be non-negative, got {self.price}")

        if not self.title:
            raise ValueError("title must not be empty")

        # Normalise condition if a raw string was accidentally passed
        if isinstance(self.condition, str):
            self.condition = Condition.from_string(self.condition)

        # Normalise source similarly
        if isinstance(self.source, str):
            self.source = Source(self.source.lower())

    def __str__(self) -> str:  # pragma: no cover
        return (
            f"[{self.source.value.upper()}] {self.title!r} "
            f"@ £{self.price:.2f} ({self.condition.value}) — {self.location}"
        )
