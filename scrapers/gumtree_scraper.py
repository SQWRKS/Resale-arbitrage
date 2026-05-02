"""
Gumtree UK scraper.

Gumtree (gumtree.com) is a UK classifieds site that renders most content
server-side, making it more amenable to HTML scraping than Facebook.

.. warning::
    Scraping Gumtree may violate their Terms of Service.
    Always respect robots.txt and rate-limit your requests.
"""

from __future__ import annotations

import logging
import re
from typing import Optional
from urllib.parse import quote_plus, urljoin

from bs4 import BeautifulSoup

from models.listing import Condition, Listing, Source
from scrapers.base import BaseScraper

logger = logging.getLogger(__name__)

GUMTREE_BASE_URL = "https://www.gumtree.com"
GUMTREE_SEARCH_URL = "https://www.gumtree.com/search"


class GumtreeScraper(BaseScraper):
    """
    Scraper for Gumtree UK classified listings.

    Parses HTML search result pages into :class:`~models.listing.Listing`
    objects.  Returns an empty list and logs a warning on any error.
    """

    def search(
        self,
        keywords: str,
        max_price: float = 10_000.0,
        location: str = "",
        max_results: int = 50,
    ) -> list[Listing]:
        """
        Search Gumtree for *keywords* up to *max_price*.

        Parameters
        ----------
        keywords:
            Search query string.
        max_price:
            Maximum asking price in GBP.
        location:
            UK location string or postcode (used as Gumtree location filter).
        max_results:
            Upper limit on returned listings.

        Returns
        -------
        list[Listing]
            Parsed listings; empty list on failure.
        """
        url = self._build_url(keywords, max_price, location)
        response = self._get(url)
        if response is None:
            logger.warning("Gumtree: HTTP request failed for query '%s'.", keywords)
            return []

        try:
            listings = self._parse_results_page(response.text, max_results)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Gumtree parse error for '%s': %s", keywords, exc)
            return []

        logger.info("Gumtree: found %d listings for '%s'.", len(listings), keywords)
        self._polite_sleep()
        return listings

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _build_url(self, keywords: str, max_price: float, location: str) -> str:
        """Construct a Gumtree search URL."""
        params = {
            "search_query": keywords,
            "search_location": location or "uk",
            "search_category": "all",
            "max_price": int(max_price),
        }
        query = "&".join(f"{k}={quote_plus(str(v))}" for k, v in params.items())
        return f"{GUMTREE_SEARCH_URL}?{query}"

    def _parse_results_page(self, html: str, max_results: int) -> list[Listing]:
        """Extract all listing cards from a Gumtree results page."""
        soup = BeautifulSoup(html, "lxml")
        listings: list[Listing] = []

        # Primary selector: article tags with data-q attribute
        articles = soup.select("article[data-q='search-result-anchor']")
        if not articles:
            # Fallback: any article with class listing-maxi or listing-mini
            articles = soup.find_all("article", class_=re.compile(r"listing-(maxi|mini|results)"))
        if not articles:
            # Last resort: look for list items with price spans
            articles = soup.select("li.listing-maxi, li.listing-mini, li[data-listing-id]")

        for article in articles[:max_results]:
            listing = self._parse_article(article)
            if listing:
                listings.append(listing)

        return listings

    def _parse_article(self, article) -> Optional[Listing]:
        """Parse a single Gumtree result card into a Listing."""
        # Title
        title_tag = (
            article.find("a", class_=re.compile(r"listing-link|title"))
            or article.find(["h2", "h3"])
        )
        if not title_tag:
            return None
        title = title_tag.get_text(strip=True)
        if not title:
            return None

        # URL
        href = title_tag.get("href", "") if title_tag.name == "a" else ""
        if not href:
            link = article.find("a", href=True)
            href = link["href"] if link else ""
        url = urljoin(GUMTREE_BASE_URL, href) if href else ""

        # Price
        price_tag = article.find(class_=re.compile(r"listing-price|price"))
        price_text = price_tag.get_text(strip=True) if price_tag else ""
        price = self._safe_price(price_text)
        if price <= 0:
            return None

        # Location
        location_tag = article.find(class_=re.compile(r"listing-location|location"))
        location = location_tag.get_text(strip=True) if location_tag else ""

        # Description
        desc_tag = article.find(class_=re.compile(r"listing-description|description"))
        description = desc_tag.get_text(strip=True) if desc_tag else ""

        # Images
        images: list[str] = []
        img_tags = article.find_all("img", src=True)
        for img in img_tags:
            src = img.get("src", "") or img.get("data-src", "")
            if src and not src.endswith("1x1.png"):
                images.append(src)

        # Condition — Gumtree doesn't reliably expose this so we leave UNKNOWN
        condition = Condition.UNKNOWN
        cond_tag = article.find(class_=re.compile(r"condition"))
        if cond_tag:
            condition = Condition.from_string(cond_tag.get_text(strip=True))

        # Seller info
        seller_tag = article.find(class_=re.compile(r"seller|advertiser"))
        seller_name = seller_tag.get_text(strip=True) if seller_tag else ""

        return Listing(
            title=title[:200],
            price=price,
            source=Source.GUMTREE,
            location=location,
            description=description[:1000],
            images=images,
            url=url,
            seller_name=seller_name,
            condition=condition,
        )
