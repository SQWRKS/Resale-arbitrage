"""
Facebook Marketplace UK scraper.

Facebook aggressively blocks automated access — this scraper makes a
best-effort attempt using rotating user-agents and polite delays.  It
returns an empty list and logs a warning whenever scraping is blocked,
so the rest of the pipeline is never interrupted.

.. warning::
    Scraping Facebook Marketplace may violate their Terms of Service.
    Use this module responsibly and only for personal research.
"""

from __future__ import annotations

import logging
import re
from typing import Optional

from bs4 import BeautifulSoup

from models.listing import Condition, Listing, Source
from scrapers.base import BaseScraper

logger = logging.getLogger(__name__)

FACEBOOK_MARKETPLACE_URL = (
    "https://www.facebook.com/marketplace/uk/search/"
    "?query={keywords}&minPrice=0&maxPrice={max_price}"
)


class FacebookScraper(BaseScraper):
    """
    Scraper for Facebook Marketplace UK listings.

    Facebook renders marketplace content client-side via JavaScript, so
    HTML scraping yields limited results.  The scraper attempts to parse
    whatever server-rendered content is available.  When Facebook returns
    a login wall or CAPTCHA, the method returns an empty list.
    """

    def search(
        self,
        keywords: str,
        max_price: float = 10_000.0,
        location: str = "",
        max_results: int = 50,
    ) -> list[Listing]:
        """
        Search Facebook Marketplace for *keywords*.

        Returns an empty list if scraping is blocked or fails.
        """
        url = FACEBOOK_MARKETPLACE_URL.format(
            keywords=keywords.replace(" ", "+"),
            max_price=int(max_price),
        )
        response = self._get(url)
        if response is None:
            logger.warning("Facebook Marketplace: HTTP request failed for query '%s'.", keywords)
            return []

        # Detect login-wall redirect
        if "login" in response.url.lower() or "login" in response.text[:500].lower():
            logger.warning(
                "Facebook Marketplace requires login — cannot scrape without authentication. "
                "Returning empty results for '%s'.",
                keywords,
            )
            return []

        try:
            listings = self._parse_page(response.text, keywords, max_results)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Facebook Marketplace parse error for '%s': %s", keywords, exc)
            return []

        logger.info("Facebook Marketplace: found %d listings for '%s'.", len(listings), keywords)
        self._polite_sleep()
        return listings

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _parse_page(self, html: str, keywords: str, max_results: int) -> list[Listing]:
        """Parse server-rendered HTML from a Facebook Marketplace search page."""
        soup = BeautifulSoup(html, "lxml")
        listings: list[Listing] = []

        # Facebook's server-rendered markup uses aria-label on listing cards
        cards = soup.find_all("div", attrs={"aria-label": True})

        for card in cards[:max_results]:
            listing = self._parse_card(card, keywords)
            if listing:
                listings.append(listing)

        # Fallback: scan for JSON-LD or structured data blobs
        if not listings:
            listings = self._parse_json_ld(html, keywords, max_results)

        return listings

    def _parse_card(self, card, keywords: str) -> Optional[Listing]:
        """Extract a Listing from a single marketplace card element."""
        label = card.get("aria-label", "")
        if not label or len(label) < 3:
            return None

        # Try to find price in the card text
        text = card.get_text(" ", strip=True)
        price = self._safe_price(text)
        if price <= 0:
            return None

        # Try to find a URL
        link_tag = card.find("a", href=True)
        url = ""
        if link_tag:
            href = link_tag["href"]
            if href.startswith("/"):
                url = f"https://www.facebook.com{href}"
            else:
                url = href

        # Image
        img_tag = card.find("img", src=True)
        images = [img_tag["src"]] if img_tag else []

        # Location from card text (heuristic: look for postcode pattern or "in <City>")
        location = ""
        loc_match = re.search(r"\bin\s+([A-Z][a-zA-Z\s]{2,25})", text)
        if loc_match:
            location = loc_match.group(1).strip()

        return Listing(
            title=label[:200],
            price=price,
            source=Source.FACEBOOK,
            location=location,
            images=images,
            url=url,
            condition=Condition.UNKNOWN,
        )

    def _parse_json_ld(self, html: str, keywords: str, max_results: int) -> list[Listing]:
        """
        Attempt to extract listings from JSON-LD script blocks embedded in the page.
        This is a secondary fallback when card parsing yields nothing.
        """
        import json

        soup = BeautifulSoup(html, "lxml")
        listings: list[Listing] = []

        for script in soup.find_all("script", type="application/ld+json"):
            try:
                data = json.loads(script.string or "")
            except (json.JSONDecodeError, TypeError):
                continue

            items = data if isinstance(data, list) else [data]
            for item in items:
                if item.get("@type") not in ("Product", "Offer", "ItemPage"):
                    continue
                title = item.get("name", "")
                price_info = item.get("offers", {})
                price = self._safe_price(str(price_info.get("price", 0)))
                if not title or price <= 0:
                    continue
                listings.append(
                    Listing(
                        title=title[:200],
                        price=price,
                        source=Source.FACEBOOK,
                        url=item.get("url", ""),
                        condition=Condition.UNKNOWN,
                    )
                )
                if len(listings) >= max_results:
                    break
            if len(listings) >= max_results:
                break

        return listings
