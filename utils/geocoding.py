"""
Geocoding utilities for UK postcodes.

Uses the free postcodes.io API (https://postcodes.io) — no API key required.
Postcode lookups are cached in memory to minimise network requests.
"""

from __future__ import annotations

import logging
import math
from typing import Optional

import requests

logger = logging.getLogger(__name__)

POSTCODES_IO_URL = "https://api.postcodes.io/postcodes/{postcode}"

# Simple in-process LRU-style cache for postcode lookups
_postcode_cache: dict[str, tuple[float, float]] = {}

EARTH_RADIUS_MILES = 3_958.8


def postcode_to_latlong(postcode: str) -> Optional[tuple[float, float]]:
    """
    Convert a UK postcode to (latitude, longitude) using postcodes.io.

    Results are cached in memory for the lifetime of the process.

    Parameters
    ----------
    postcode:
        UK postcode string (e.g. ``"SW1A 1AA"`` or ``"SW1A1AA"``).

    Returns
    -------
    tuple[float, float] | None
        ``(latitude, longitude)`` or ``None`` if the lookup fails.
    """
    normalised = postcode.strip().upper().replace(" ", "")
    if normalised in _postcode_cache:
        return _postcode_cache[normalised]

    url = POSTCODES_IO_URL.format(postcode=normalised)
    try:
        response = requests.get(url, timeout=5)
        response.raise_for_status()
        data = response.json()
    except requests.RequestException as exc:
        logger.warning("Postcode lookup failed for '%s': %s", postcode, exc)
        return None

    result = data.get("result")
    if not result:
        logger.warning("No result from postcodes.io for postcode '%s'.", postcode)
        return None

    lat = result.get("latitude")
    lon = result.get("longitude")
    if lat is None or lon is None:
        return None

    coords = (float(lat), float(lon))
    _postcode_cache[normalised] = coords
    return coords


def haversine_distance(
    lat1: float, lon1: float, lat2: float, lon2: float
) -> float:
    """
    Calculate the great-circle distance between two points on Earth.

    Uses the Haversine formula.

    Parameters
    ----------
    lat1, lon1:
        Coordinates of point 1 (decimal degrees).
    lat2, lon2:
        Coordinates of point 2 (decimal degrees).

    Returns
    -------
    float
        Distance in miles.
    """
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)

    a = math.sin(d_phi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))

    return EARTH_RADIUS_MILES * c


def filter_by_distance(
    listings: list,
    origin_postcode: str,
    max_miles: float,
) -> list:
    """
    Filter a list of :class:`~models.listing.Listing` objects by distance
    from an origin postcode.

    Listings without valid coordinates are resolved via postcodes.io if they
    have a ``postcode`` field; otherwise they are **kept** (conservative approach
    — don't silently discard items we can't geolocate).

    Parameters
    ----------
    listings:
        List of Listing objects.
    origin_postcode:
        The buyer's postcode (used as the origin point).
    max_miles:
        Maximum distance in miles.

    Returns
    -------
    list
        Filtered list of Listing objects within *max_miles*.
    """
    origin = postcode_to_latlong(origin_postcode)
    if origin is None:
        logger.warning(
            "Could not geocode origin postcode '%s' — returning all listings.", origin_postcode
        )
        return listings

    origin_lat, origin_lon = origin
    filtered = []

    for listing in listings:
        # Use existing coordinates if available
        if listing.latitude is not None and listing.longitude is not None:
            dist = haversine_distance(origin_lat, origin_lon, listing.latitude, listing.longitude)
            if dist <= max_miles:
                filtered.append(listing)
            continue

        # Try geocoding via the listing's postcode
        if listing.postcode:
            coords = postcode_to_latlong(listing.postcode)
            if coords:
                listing.latitude, listing.longitude = coords
                dist = haversine_distance(origin_lat, origin_lon, *coords)
                if dist <= max_miles:
                    filtered.append(listing)
                continue

        # No location data — include conservatively
        filtered.append(listing)

    return filtered
