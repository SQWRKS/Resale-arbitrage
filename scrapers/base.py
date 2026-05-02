"""
Abstract base class for all marketplace scrapers.

Scrapers differ from connectors in that they retrieve data by parsing
HTML rather than calling an official API.
"""

from __future__ import annotations

import abc
import random
import time
from typing import Any

import requests

from models.listing import Listing

# Realistic desktop browser user-agent strings for rotation
_USER_AGENTS: list[str] = [
    (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    ),
    (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/605.1.15 (KHTML, like Gecko) "
        "Version/17.2 Safari/605.1.15"
    ),
    (
        "Mozilla/5.0 (X11; Linux x86_64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/119.0.0.0 Safari/537.36"
    ),
    (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:121.0) "
        "Gecko/20100101 Firefox/121.0"
    ),
]


class BaseScraper(abc.ABC):
    """
    Abstract base for HTML-scraping marketplace adapters.

    Provides shared utilities:
    - Rotating user-agent headers
    - Polite delay between requests
    - Centralised HTTP session
    """

    MIN_DELAY: float = 1.5  # seconds between requests
    MAX_DELAY: float = 4.0  # upper bound of random jitter

    def __init__(self, config: dict[str, Any] | None = None) -> None:
        self.config: dict[str, Any] = config or {}
        self._session = requests.Session()
        self._rotate_user_agent()

    # ------------------------------------------------------------------
    # Abstract interface
    # ------------------------------------------------------------------

    @abc.abstractmethod
    def search(
        self,
        keywords: str,
        max_price: float = 10_000.0,
        location: str = "",
        max_results: int = 50,
    ) -> list[Listing]:
        """
        Scrape listings matching *keywords*.

        Implementations **must** return an empty list rather than raising
        an exception when the scrape fails.

        Parameters
        ----------
        keywords:
            Search query.
        max_price:
            Upper price bound in GBP.
        location:
            Location hint (postcode or city).
        max_results:
            Maximum number of listings to return.
        """

    # ------------------------------------------------------------------
    # Shared helpers
    # ------------------------------------------------------------------

    def _rotate_user_agent(self) -> None:
        """Pick a random user-agent and update the session headers."""
        self._session.headers.update(
            {
                "User-Agent": random.choice(_USER_AGENTS),
                "Accept-Language": "en-GB,en;q=0.9",
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            }
        )

    def _polite_sleep(self) -> None:
        """Sleep a random duration to stay polite towards the target site."""
        delay = random.uniform(self.MIN_DELAY, self.MAX_DELAY)
        time.sleep(delay)

    def _get(self, url: str, **kwargs: Any) -> requests.Response | None:
        """
        Perform a GET request, rotating the user-agent first.

        Returns ``None`` on any network or HTTP error.
        """
        self._rotate_user_agent()
        try:
            response = self._session.get(url, timeout=15, **kwargs)
            response.raise_for_status()
            return response
        except requests.RequestException:
            return None

    @staticmethod
    def _safe_price(text: str) -> float:
        """
        Extract a GBP price from a raw string like ``"£24.99"`` or ``"24.99"``.

        Returns ``0.0`` if no valid price can be parsed.
        """
        import re

        matches = re.findall(r"[\d,]+\.?\d*", text.replace(",", ""))
        for match in matches:
            try:
                value = float(match)
                if 0 < value < 1_000_000:
                    return value
            except ValueError:
                pass
        return 0.0
