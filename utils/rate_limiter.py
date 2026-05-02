"""
Token bucket rate limiter.

Provides a thread-safe :class:`RateLimiter` that can be used to throttle
outgoing requests to external APIs and websites.
"""

from __future__ import annotations

import threading
import time


class RateLimiter:
    """
    Token bucket rate limiter.

    A token is added to the bucket at the configured rate.  Callers invoke
    :meth:`wait` before making an external request; the method blocks until
    a token is available.

    Parameters
    ----------
    requests_per_second:
        Maximum average throughput (tokens per second).  A value of 1.0
        means at most one request per second.
    burst:
        Maximum number of tokens that can accumulate (default equals
        ``requests_per_second``, allowing a minimal burst).
    """

    def __init__(
        self,
        requests_per_second: float = 1.0,
        burst: float | None = None,
    ) -> None:
        if requests_per_second <= 0:
            raise ValueError("requests_per_second must be positive")
        self.rate = requests_per_second
        self.burst = burst if burst is not None else max(1.0, requests_per_second)
        self._tokens: float = self.burst
        self._last_refill: float = time.monotonic()
        self._lock = threading.Lock()

    def wait(self) -> None:
        """
        Block until a token is available, then consume one token.

        This method is thread-safe and can be called from multiple threads
        concurrently.
        """
        while True:
            with self._lock:
                self._refill()
                if self._tokens >= 1.0:
                    self._tokens -= 1.0
                    return
                # Calculate how long until the next token becomes available
                deficit = 1.0 - self._tokens
                sleep_duration = deficit / self.rate

            time.sleep(sleep_duration)

    def _refill(self) -> None:
        """Add tokens proportional to elapsed time (called under the lock)."""
        now = time.monotonic()
        elapsed = now - self._last_refill
        new_tokens = elapsed * self.rate
        self._tokens = min(self.burst, self._tokens + new_tokens)
        self._last_refill = now

    @property
    def available_tokens(self) -> float:
        """Current number of available tokens (informational, not thread-safe read)."""
        with self._lock:
            self._refill()
            return self._tokens
