"""
Vinted UK scraper.

Vinted exposes an unofficial JSON API that returns structured data,
making it more reliable than pure HTML scraping.  This module targets
clothing and fashion items, which is Vinted's primary category.

.. warning::
    Using Vinted's unofficial API endpoints may violate their Terms of Service.
    Use responsibly and only for personal research.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Optional
from urllib.parse import quote_plus

from models.listing import Condition, Listing, Source
from scrapers.base import BaseScraper

logger = logging.getLogger(__name__)

VINTED_API_URL = "https://www.vinted.co.uk/api/v2/catalog/items"
VINTED_ITEM_URL = "https://www.vinted.co.uk/items/{item_id}"

# Map Vinted condition IDs to our Condition enum
_VINTED_CONDITIONS: dict[int, Condition] = {
    6: Condition.NEW,          # New with tags
    1: Condition.LIKE_NEW,     # Like new
    2: Condition.GOOD,         # Good
    3: Condition.FAIR,         # Satisfactory
    4: Condition.POOR,         # Poor (not present in newer API, kept for compatibility)
}


def _parse_vinted_condition(raw: int | str) -> Condition:
    """Convert a Vinted condition identifier to our Condition enum."""
    try:
        condition_id = int(raw)
        return _VINTED_CONDITIONS.get(condition_id, Condition.UNKNOWN)
    except (TypeError, ValueError):
        return Condition.from_string(str(raw))


class VintedScraper(BaseScraper):
    """
    Scraper / API client for Vinted UK.

    Calls Vinted's unofficial catalogue API to retrieve clothing and fashion
    listings.  Falls back gracefully to an empty list when the API is
    unavailable.
    """

    def __init__(self, config=None) -> None:
        super().__init__(config)
        # Vinted requires a session cookie from a browser visit before the API responds
        self._session.headers.update(
            {
                "Accept": "application/json, text/plain, */*",
                "Accept-Language": "en-GB,en;q=0.9",
                "Referer": "https://www.vinted.co.uk/",
                "Origin": "https://www.vinted.co.uk",
            }
        )
        self._cookie_initialised = False

    def search(
        self,
        keywords: str,
        max_price: float = 10_000.0,
        location: str = "",
        max_results: int = 50,
    ) -> list[Listing]:
        """
        Search Vinted for fashion/clothing items matching *keywords*.

        Returns an empty list if the API is unavailable.
        """
        if not self._cookie_initialised:
            self._initialise_session()

        try:
            raw_items = self._call_api(keywords, max_price, max_results)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Vinted API error for '%s': %s", keywords, exc)
            return []

        listings = [self._parse_item(item) for item in raw_items]
        listings = [l for l in listings if l is not None]

        logger.info("Vinted: found %d listings for '%s'.", len(listings), keywords)
        self._polite_sleep()
        return listings

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _initialise_session(self) -> None:
        """
        Visit the Vinted homepage to obtain session cookies required by the API.
        """
        response = self._get("https://www.vinted.co.uk/")
        if response is not None:
            self._cookie_initialised = True
        else:
            logger.debug("Vinted: could not initialise session cookies.")

    def _call_api(self, keywords: str, max_price: float, max_results: int) -> list[dict]:
        """Call the Vinted catalogue JSON API and return raw item dicts."""
        params = {
            "search_text": keywords,
            "price_to": int(max_price),
            "per_page": min(max_results, 96),
            "order": "relevance",
        }
        response = self._get(VINTED_API_URL, params=params)
        if response is None:
            logger.warning("Vinted: no response from API for '%s'.", keywords)
            return []

        try:
            data = response.json()
        except ValueError:
            logger.warning("Vinted: non-JSON response for '%s'.", keywords)
            return []

        return data.get("items", [])

    def _parse_item(self, item: dict) -> Optional[Listing]:
        """Convert a Vinted API item dict to a Listing object."""
        title = item.get("title", "")
        if not title:
            return None

        price_str = item.get("price", "0")
        try:
            price = float(price_str)
        except (TypeError, ValueError):
            price = self._safe_price(str(price_str))
        if price <= 0:
            return None

        item_id = item.get("id", "")
        url = VINTED_ITEM_URL.format(item_id=item_id) if item_id else ""

        # Images
        photos = item.get("photos", [])
        images = [p.get("url", p.get("full_size_url", "")) for p in photos if p]
        images = [img for img in images if img]

        # Condition
        condition = _parse_vinted_condition(item.get("status_id", 0) or item.get("condition", 0))

        # Location (Vinted returns city name)
        user_info = item.get("user", {})
        location = user_info.get("city", "") or ""

        # Seller info
        seller_name = user_info.get("login", "")
        seller_rating = None
        feedback = user_info.get("feedback_reputation")
        if feedback is not None:
            try:
                seller_rating = float(feedback)
            except (TypeError, ValueError):
                pass

        # Posted date
        posted_date: Optional[datetime] = None
        created_at = item.get("created_at_ts") or item.get("created_at")
        if created_at:
            try:
                posted_date = datetime.fromtimestamp(int(created_at), tz=timezone.utc)
            except (TypeError, ValueError, OSError):
                pass

        # Shipping
        shipping_available = bool(item.get("can_be_sold", True))
        shipping_cost_raw = item.get("service_fee", 0)
        try:
            shipping_cost = float(shipping_cost_raw)
        except (TypeError, ValueError):
            shipping_cost = 0.0

        return Listing(
            id=f"vinted_{item_id}",
            title=title[:200],
            price=price,
            source=Source.VINTED,
            location=location,
            condition=condition,
            images=images,
            url=url,
            seller_name=seller_name,
            seller_rating=seller_rating,
            shipping_available=shipping_available,
            shipping_cost=shipping_cost,
            posted_date=posted_date,
            category="Clothing",
        )
