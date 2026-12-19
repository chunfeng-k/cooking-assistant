from __future__ import annotations

import math
import threading
import time
from collections import OrderedDict, deque
from collections.abc import Callable
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class RateLimitDecision:
    """Result of one rate-limit check."""

    allowed: bool
    retry_after_seconds: int = 0


class SlidingWindowRateLimiter:
    """In-process sliding-window limiter keyed by client identity."""

    def __init__(
        self,
        *,
        limit: int,
        window_seconds: float = 60.0,
        max_keys: int = 10_000,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if limit < 1:
            raise ValueError("limit must be at least 1")
        if window_seconds <= 0:
            raise ValueError("window_seconds must be positive")
        self._limit = limit
        self._window_seconds = window_seconds
        self._max_keys = max_keys
        self._clock = clock
        self._entries: OrderedDict[str, deque[float]] = OrderedDict()
        self._lock = threading.Lock()

    def clear(self) -> None:
        """Drop all in-memory windows (used by focused tests and maintenance)."""

        with self._lock:
            self._entries.clear()

    def check(self, key: str) -> RateLimitDecision:
        """Record one request for key and report whether it is allowed."""

        now = self._clock()
        cutoff = now - self._window_seconds
        with self._lock:
            timestamps = self._entries.get(key)
            if timestamps is None:
                timestamps = deque()
                self._entries[key] = timestamps
            else:
                self._entries.move_to_end(key)

            while timestamps and timestamps[0] <= cutoff:
                timestamps.popleft()

            if len(timestamps) >= self._limit:
                retry_after = max(1, math.ceil(timestamps[0] + self._window_seconds - now))
                return RateLimitDecision(
                    allowed=False,
                    retry_after_seconds=retry_after,
                )

            timestamps.append(now)
            if len(self._entries) > self._max_keys:
                self._entries.popitem(last=False)
            return RateLimitDecision(allowed=True)
