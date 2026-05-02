"""
eBay UK API connector.

Uses the eBay Finding API (v1) for active listings and the eBay Browse
API (v1) for sold/completed listings.  Falls back to mock data when no
app_id is configured so that the rest of the pipeline can be exercised
without a live API key.
"""

from __future__ import annotations

import logging
import time
from datetime import datetime, timezone
from typing import Any, Optional
from urllib.parse import urlencode

import requests

from connectors.base import BaseConnector
from models.listing import Condition, Listing, Source

logger = logging.getLogger(__name__)

# eBay category ID mapping (UK)
EBAY_CATEGORY_MAP: dict[str, str] = {
    "electronics": "9355",
    "phones": "15032",
    "clothing": "11450",
    "shoes": "63889",
    "furniture": "3197",
    "toys": "220",
    "sports": "888",
    "books": "267",
    "music": "11233",
    "garden": "625",
}

FINDING_API_URL = "https://svcs.ebay.com/services/search/FindingService/v1"
BROWSE_API_URL = "https://api.ebay.com/buy/browse/v1/item_summary/search"

_MOCK_SOLD_LISTINGS: list[dict] = [
    {"price": 320.0, "title": "Mock item sold", "condition": "used", "sold_date": "2024-01-10"},
    {"price": 290.0, "title": "Mock item sold", "condition": "used", "sold_date": "2024-01-08"},
    {"price": 350.0, "title": "Mock item sold", "condition": "used", "sold_date": "2024-01-06"},
    {"price": 310.0, "title": "Mock item sold", "condition": "good", "sold_date": "2024-01-05"},
    {"price": 330.0, "title": "Mock item sold", "condition": "good", "sold_date": "2024-01-04"},
    {"price": 300.0, "title": "Mock item sold", "condition": "used", "sold_date": "2024-01-03"},
    {"price": 340.0, "title": "Mock item sold", "condition": "like_new", "sold_date": "2024-01-02"},
    {"price": 305.0, "title": "Mock item sold", "condition": "used", "sold_date": "2024-01-01"},
    {"price": 315.0, "title": "Mock item sold", "condition": "good", "sold_date": "2023-12-30"},
    {"price": 325.0, "title": "Mock item sold", "condition": "used", "sold_date": "2023-12-28"},
]


def _parse_ebay_condition(condition_str: str) -> Condition:
    """Map an eBay condition label to our :class:`~models.listing.Condition`."""
    mapping = {
        "New": Condition.NEW,
        "New with tags": Condition.NEW,
        "New without tags": Condition.NEW,
        "New with defects": Condition.FAIR,
        "Manufacturer refurbished": Condition.LIKE_NEW,
        "Seller refurbished": Condition.GOOD,
        "Used": Condition.GOOD,
        "Very Good": Condition.LIKE_NEW,
        "Good": Condition.GOOD,
        "Acceptable": Condition.FAIR,
        "For parts or not working": Condition.POOR,
    }
    return mapping.get(condition_str, Condition.UNKNOWN)


def _safe_float(value: Any, default: float = 0.0) -> float:
    """Convert *value* to float, returning *default* on failure."""
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


class EbayConnector(BaseConnector):
    """
    Connector for the eBay UK marketplace.

    Wraps:
    - Finding API  — search active listings.
    - Browse API   — search sold/completed listings for market-value research.

    When no ``app_id`` is configured (or the API call fails), the connector
    falls back to small mock datasets so the rest of the pipeline remains
    functional.
    """

    def __init__(self, config: dict[str, Any]) -> None:
        super().__init__(config)
        self.app_id: str = config.get("app_id", "")
        self.site_id: str = config.get("site_id", "EBAY-GB")
        self._session = requests.Session()
        self._session.headers.update(
            {
                "User-Agent": "ResaleArbitrage/1.0",
                "Accept": "application/json",
            }
        )

    # ------------------------------------------------------------------
    # Public interface
    # ------------------------------------------------------------------

    def search_listings(
        self,
        keywords: str,
        min_price: float = 0.0,
        max_price: float = 10_000.0,
        location: str = "",
        category: str = "",
        max_results: int = 100,
    ) -> list[Listing]:
        """
        Search active eBay UK listings using the Finding API.

        Returns an empty list and logs a warning when the API key is
        absent or the call fails.
        """
        if not self.app_id or self.app_id == "YOUR_EBAY_APP_ID":
            logger.warning("eBay app_id not configured — returning mock active listings.")
            return self._mock_active_listings(keywords, min_price, max_price)

        params = self._build_finding_params(keywords, min_price, max_price, category, max_results)
        try:
            response = self._session.get(FINDING_API_URL, params=params, timeout=15)
            response.raise_for_status()
            data = response.json()
            return self._parse_finding_response(data)
        except requests.RequestException as exc:
            logger.warning("eBay Finding API error: %s — returning empty list.", exc)
            return []

    def get_sold_listings(
        self,
        keywords: str,
        condition: str = "",
        days_back: int = 90,
    ) -> list[dict]:
        """
        Retrieve sold/completed eBay listings using the Browse API.

        Falls back to deterministic mock data when the API is unavailable.
        """
        if not self.app_id or self.app_id == "YOUR_EBAY_APP_ID":
            logger.info("eBay app_id not configured — using mock sold listings for '%s'.", keywords)
            return self._mock_sold_listings(keywords)

        token = self._get_oauth_token()
        if not token:
            logger.warning("Could not obtain eBay OAuth token — using mock sold data.")
            return self._mock_sold_listings(keywords)

        try:
            sold_data = self._fetch_sold_via_browse(keywords, token, days_back)
            return sold_data
        except Exception as exc:  # noqa: BLE001
            logger.warning("eBay Browse API error: %s — using mock sold data.", exc)
            return self._mock_sold_listings(keywords)

    # ------------------------------------------------------------------
    # Finding API helpers
    # ------------------------------------------------------------------

    def _build_finding_params(
        self,
        keywords: str,
        min_price: float,
        max_price: float,
        category: str,
        max_results: int,
    ) -> dict:
        params: dict[str, Any] = {
            "OPERATION-NAME": "findItemsAdvanced",
            "SERVICE-VERSION": "1.0.0",
            "SECURITY-APPNAME": self.app_id,
            "RESPONSE-DATA-FORMAT": "JSON",
            "REST-PAYLOAD": "",
            "keywords": keywords,
            "paginationInput.entriesPerPage": min(max_results, 100),
            "itemFilter(0).name": "MinPrice",
            "itemFilter(0).value": str(min_price),
            "itemFilter(0).paramName": "Currency",
            "itemFilter(0).paramValue": "GBP",
            "itemFilter(1).name": "MaxPrice",
            "itemFilter(1).value": str(max_price),
            "itemFilter(1).paramName": "Currency",
            "itemFilter(1).paramValue": "GBP",
            "itemFilter(2).name": "ListingType",
            "itemFilter(2).value": "FixedPrice",
            "itemFilter(3).name": "LocatedIn",
            "itemFilter(3).value": "GB",
            "sortOrder": "BestMatch",
        }
        if category and category.lower() in EBAY_CATEGORY_MAP:
            params["categoryId"] = EBAY_CATEGORY_MAP[category.lower()]
        return params

    def _parse_finding_response(self, data: dict) -> list[Listing]:
        """Extract listings from a Finding API JSON response."""
        listings: list[Listing] = []
        try:
            wrapper = data.get("findItemsAdvancedResponse", [{}])[0]
            search_result = wrapper.get("searchResult", [{}])[0]
            items = search_result.get("item", [])
        except (KeyError, IndexError, TypeError):
            return listings

        for item in items:
            try:
                listing = self._parse_finding_item(item)
                if listing:
                    listings.append(listing)
            except Exception as exc:  # noqa: BLE001
                logger.debug("Skipping malformed eBay item: %s", exc)

        return listings

    def _parse_finding_item(self, item: dict) -> Optional[Listing]:
        """Convert a single Finding API item dict into a Listing."""
        title = item.get("title", [""])[0]
        if not title:
            return None

        price_info = item.get("sellingStatus", [{}])[0].get("currentPrice", [{}])[0]
        price = _safe_float(price_info.get("__value__", 0))

        shipping_info = item.get("shippingInfo", [{}])[0]
        shipping_cost_raw = (
            shipping_info.get("shippingServiceCost", [{}])[0].get("__value__", "0")
        )
        shipping_cost = _safe_float(shipping_cost_raw)
        shipping_available = shipping_info.get("shippingType", [""])[0] != "NoShipping"

        condition_raw = item.get("condition", [{}])[0].get("conditionDisplayName", [""])[0]
        condition = _parse_ebay_condition(condition_raw)

        location = item.get("location", [""])[0]
        country = item.get("country", ["GB"])[0]
        item_url = item.get("viewItemURL", [""])[0]
        gallery_url = item.get("galleryURL", [""])[0]
        images = [gallery_url] if gallery_url else []

        listing_id = item.get("itemId", [str(time.time())])[0]

        # Parse listed date
        listed_at: Optional[datetime] = None
        listed_str = item.get("listingInfo", [{}])[0].get("startTime", [""])[0]
        if listed_str:
            try:
                listed_at = datetime.fromisoformat(listed_str.replace("Z", "+00:00"))
            except ValueError:
                pass

        return Listing(
            id=f"ebay_{listing_id}",
            title=title,
            price=price,
            source=Source.EBAY,
            location=f"{location}, {country}",
            condition=condition,
            images=images,
            url=item_url,
            shipping_available=shipping_available,
            shipping_cost=shipping_cost,
            posted_date=listed_at,
        )

    # ------------------------------------------------------------------
    # Browse API helpers (sold items)
    # ------------------------------------------------------------------

    def _get_oauth_token(self) -> str:
        """
        Obtain an eBay OAuth application token using client credentials.

        Returns an empty string on failure.
        """
        oauth_secret = self.config.get("cert_id", "")
        if not oauth_secret:
            return ""
        try:
            resp = self._session.post(
                "https://api.ebay.com/identity/v1/oauth2/token",
                data={
                    "grant_type": "client_credentials",
                    "scope": "https://api.ebay.com/oauth/api_scope",
                },
                auth=(self.app_id, oauth_secret),
                timeout=10,
            )
            resp.raise_for_status()
            return resp.json().get("access_token", "")
        except requests.RequestException as exc:
            logger.warning("eBay OAuth failed: %s", exc)
            return ""

    def _fetch_sold_via_browse(self, keywords: str, token: str, days_back: int) -> list[dict]:
        """Call the Browse API searching for completed (sold) items."""
        headers = {
            "Authorization": f"Bearer {token}",
            "X-EBAY-C-MARKETPLACE-ID": "EBAY_GB",
        }
        params = {
            "q": keywords,
            "filter": f"buyingOptions:{{FIXED_PRICE}},conditionIds:{{3000|4000|5000}}",
            "limit": 200,
        }
        resp = self._session.get(BROWSE_API_URL, headers=headers, params=params, timeout=15)
        resp.raise_for_status()
        data = resp.json()

        results: list[dict] = []
        for item in data.get("itemSummaries", []):
            price_val = _safe_float(
                item.get("price", {}).get("value", 0)
            )
            if price_val <= 0:
                continue
            results.append(
                {
                    "price": price_val,
                    "title": item.get("title", ""),
                    "condition": item.get("condition", ""),
                    "sold_date": item.get("itemEndDate", ""),
                }
            )
        return results

    # ------------------------------------------------------------------
    # Mock data helpers
    # ------------------------------------------------------------------

    def _mock_active_listings(
        self, keywords: str, min_price: float, max_price: float
    ) -> list[Listing]:
        """Return plausible fake active listings for demo/testing."""
        base_price = 250.0
        listings = []
        for i in range(5):
            price = base_price - (i * 15)
            if not (min_price <= price <= max_price):
                continue
            listings.append(
                Listing(
                    id=f"mock_ebay_{i}",
                    title=f"{keywords} (Mock Listing {i + 1})",
                    price=price,
                    source=Source.EBAY,
                    location="London, GB",
                    condition=Condition.GOOD,
                    url=f"https://www.ebay.co.uk/itm/mock_{i}",
                    shipping_available=True,
                    shipping_cost=3.99,
                )
            )
        return listings

    def _mock_sold_listings(self, keywords: str) -> list[dict]:
        """Return the shared mock sold-listing dataset."""
        return [dict(item, title=f"{keywords} — {item['title']}") for item in _MOCK_SOLD_LISTINGS]
