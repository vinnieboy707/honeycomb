# PURPOSE: Sliding-window token limiter with Retry-After (runbook §3).
"""Sliding-window token limiter with Retry-After (runbook §3).

"HTTP 429 rate limit -> sliding-window token limiter with Retry-After."

Each client key keeps a deque of hit timestamps inside the window. No token
bucket refill arithmetic, no clock drift: a hit is allowed only if fewer than
`limit` hits happened in the last `window_seconds`.
"""

from __future__ import annotations

import threading
import time
from collections import deque
from typing import Any, Callable, Deque, Dict, Optional, Tuple


class SlidingWindowLimiter:
    def __init__(
        self,
        limit: int = 60,
        window_seconds: float = 60.0,
        clock: Optional[Callable[[], float]] = None,
        max_keys: int = 4096,
    ) -> None:
        if limit < 1:
            raise ValueError("limit must be >= 1")
        if window_seconds <= 0:
            raise ValueError("window_seconds must be > 0")
        self.limit = int(limit)
        self.window = float(window_seconds)
        self._clock = clock or time.monotonic
        self._max_keys = max_keys
        self._hits: Dict[str, Deque[float]] = {}
        self._lock = threading.Lock()
        self.allowed_total = 0
        self.rejected_total = 0

    def _prune(self, q: Deque[float], now: float) -> None:
        cutoff = now - self.window
        while q and q[0] <= cutoff:
            q.popleft()

    def check(self, key: str) -> Tuple[bool, int, int]:
        """Return (allowed, remaining, retry_after_seconds)."""
        now = self._clock()
        with self._lock:
            q = self._hits.get(key)
            if q is None:
                if len(self._hits) >= self._max_keys:
                    # drop fully idle keys before growing the map
                    for k in [k for k, v in self._hits.items() if not v]:
                        del self._hits[k]
                    if len(self._hits) >= self._max_keys:
                        self._hits.pop(next(iter(self._hits)))
                q = deque()
                self._hits[key] = q
            self._prune(q, now)
            if len(q) >= self.limit:
                retry_after = max(1, int(round((q[0] + self.window) - now + 0.4999)))
                self.rejected_total += 1
                return False, 0, retry_after
            q.append(now)
            self.allowed_total += 1
            return True, max(0, self.limit - len(q)), 0

    def reset(self, key: Optional[str] = None) -> None:
        with self._lock:
            if key is None:
                self._hits.clear()
            else:
                self._hits.pop(key, None)

    def stats(self) -> Dict[str, Any]:
        with self._lock:
            now = self._clock()
            active = 0
            for q in self._hits.values():
                self._prune(q, now)
                if q:
                    active += 1
            return {
                "limit": self.limit,
                "window_seconds": self.window,
                "tracked_keys": len(self._hits),
                "active_keys": active,
                "allowed_total": self.allowed_total,
                "rejected_total": self.rejected_total,
            }
