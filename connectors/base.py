"""
Abstract base class for all marketplace connectors.

Concrete connectors (e.g. EbayConnector) must subclass this and implement
the abstract methods.
"""

from __future__ import annotations

import abc
from typing import Any

from models.listing import Listing


class BaseConnector(abc.ABC):
    """
    Abstract base for marketplace API connectors.

    Subclasses communicate with a specific marketplace's API and are
    responsible for translating raw API responses into :class:`~models.listing.Listing`
    objects.
    """

    def __init__(self, config: dict[str, Any]) -> None:
        """
        Initialise the connector.

        Parameters
        ----------
        config:
            The connector-specific section of the application configuration.
        """
        self.config = config

    @abc.abstractmethod
    def search_listings(
        self,
        keywords: str,
        min_price: float = 0.0,
        max_price: float = 10_000.0,
        location: str = "",
        category: str = "",
    ) -> list[Listing]:
        """
        Search active listings matching *keywords*.

        Parameters
        ----------
        keywords:
            Search query string.
        min_price / max_price:
            Price range filter (inclusive) in GBP.
        location:
            Geographic location filter (postcode or city name).
        category:
            Marketplace category to restrict the search to.

        Returns
        -------
        list[Listing]
            Normalised listings; empty list if the query fails.
        """

    @abc.abstractmethod
    def get_sold_listings(
        self,
        keywords: str,
        condition: str = "",
        days_back: int = 90,
    ) -> list[dict]:
        """
        Retrieve recently *sold* listings matching *keywords*.

        Used by the market-value estimation engine to build price statistics.

        Parameters
        ----------
        keywords:
            Search query string.
        condition:
            Condition filter (e.g. ``"used"``).
        days_back:
            Look-back window in days (default 90).

        Returns
        -------
        list[dict]
            Raw sold-listing dictionaries containing at minimum
            ``{"price": float, "title": str}``.
        """
