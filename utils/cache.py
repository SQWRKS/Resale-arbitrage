"""
Local file-based JSON cache with per-entry TTL support.

Cache files are stored under ``~/.resale_arbitrage/cache/``.  Each key maps
to one ``.json`` file containing both the value and an expiry timestamp.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import time
from pathlib import Path
from typing import Any, Optional

logger = logging.getLogger(__name__)

_DEFAULT_CACHE_DIR = Path.home() / ".resale_arbitrage" / "cache"
_DEFAULT_TTL = 86_400  # 24 hours


def _safe_filename(key: str) -> str:
    """
    Convert an arbitrary cache key to a safe filesystem filename.

    Uses SHA-256 to ensure the name is always valid and collision-resistant.
    """
    digest = hashlib.sha256(key.encode()).hexdigest()
    return f"{digest}.json"


class FileCache:
    """
    Simple file-based key-value cache with TTL expiry.

    Parameters
    ----------
    cache_dir:
        Directory in which to store cache files.
        Defaults to ``~/.resale_arbitrage/cache/``.
    default_ttl:
        Default time-to-live in seconds (default 86 400 = 24 hours).
    """

    def __init__(
        self,
        cache_dir: str | Path | None = None,
        default_ttl: int = _DEFAULT_TTL,
    ) -> None:
        self.cache_dir = Path(cache_dir) if cache_dir else _DEFAULT_CACHE_DIR
        self.default_ttl = default_ttl
        self._ensure_dir()

    # ------------------------------------------------------------------
    # Public interface
    # ------------------------------------------------------------------

    def get(self, key: str) -> Optional[Any]:
        """
        Retrieve a cached value by *key*.

        Returns ``None`` if the key does not exist or has expired.
        """
        path = self._path(key)
        if not path.exists():
            return None

        try:
            with path.open("r", encoding="utf-8") as fh:
                envelope = json.load(fh)
        except (json.JSONDecodeError, OSError) as exc:
            logger.debug("Cache read error for key '%s': %s", key, exc)
            return None

        if time.time() > envelope.get("expires_at", 0):
            logger.debug("Cache expired for key '%s'.", key)
            self._delete(path)
            return None

        return envelope.get("value")

    def set(self, key: str, value: Any, ttl_seconds: int | None = None) -> None:
        """
        Store *value* under *key* with a TTL.

        Parameters
        ----------
        key:
            Cache key string.
        value:
            JSON-serialisable value.
        ttl_seconds:
            Time-to-live in seconds.  Uses ``default_ttl`` if omitted.
        """
        ttl = ttl_seconds if ttl_seconds is not None else self.default_ttl
        envelope = {
            "key": key,
            "value": value,
            "created_at": time.time(),
            "expires_at": time.time() + ttl,
        }
        path = self._path(key)
        try:
            with path.open("w", encoding="utf-8") as fh:
                json.dump(envelope, fh, ensure_ascii=False, indent=2)
        except OSError as exc:
            logger.warning("Cache write error for key '%s': %s", key, exc)

    def delete(self, key: str) -> None:
        """Remove a cache entry by *key* (no-op if it does not exist)."""
        self._delete(self._path(key))

    def clear(self) -> int:
        """
        Delete all cache files.

        Returns
        -------
        int
            Number of files deleted.
        """
        count = 0
        for cache_file in self.cache_dir.glob("*.json"):
            try:
                cache_file.unlink()
                count += 1
            except OSError:
                pass
        logger.info("Cache cleared: %d file(s) deleted.", count)
        return count

    def purge_expired(self) -> int:
        """
        Remove expired cache entries.

        Returns
        -------
        int
            Number of expired files deleted.
        """
        count = 0
        now = time.time()
        for cache_file in self.cache_dir.glob("*.json"):
            try:
                with cache_file.open("r", encoding="utf-8") as fh:
                    envelope = json.load(fh)
                if now > envelope.get("expires_at", 0):
                    cache_file.unlink()
                    count += 1
            except (json.JSONDecodeError, OSError):
                pass
        return count

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _path(self, key: str) -> Path:
        return self.cache_dir / _safe_filename(key)

    def _ensure_dir(self) -> None:
        self.cache_dir.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _delete(path: Path) -> None:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass
