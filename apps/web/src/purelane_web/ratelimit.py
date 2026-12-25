"""A per-visitor limit on checks: at most ``per_minute`` in any 60-second window. In memory
only (one process serves the demo): each visitor's address and the times of its checks in the
last minute, never the text; a visitor idle for a minute is dropped at the next check. Safe
to share between threads."""

from __future__ import annotations

import math
import threading
import time
from collections import deque
from collections.abc import Callable

WINDOW_S = 60.0


class RateLimiter:
    def __init__(
        self,
        per_minute: int,
        *,
        max_visitors: int = 10_000,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if per_minute < 1 or max_visitors < 1:
            raise ValueError("per_minute and max_visitors must be at least 1")
        self.per_minute = per_minute
        self.max_visitors = max_visitors
        self._clock = clock
        self._lock = threading.Lock()
        self._seen: dict[str, deque[float]] = {}
        self._swept = clock()

    def __len__(self) -> int:
        return len(self._seen)

    def take(self, visitor: str) -> int | None:
        """Count one check for ``visitor``. Returns None if it may run, otherwise the whole
        seconds until it may (for ``Retry-After``); a refused check is not counted."""
        now = self._clock()
        with self._lock:
            if now - self._swept >= WINDOW_S:
                self._forget_idle(now)
            times = self._seen.get(visitor)
            if times is None:
                if len(self._seen) >= self.max_visitors:
                    self._forget_idle(now)
                if len(self._seen) >= self.max_visitors:
                    # Every slot is held by a visitor active in the last minute: refusing a
                    # newcomer is safer than letting memory grow without bound.
                    return math.ceil(WINDOW_S)
                times = self._seen[visitor] = deque()
            while times and times[0] <= now - WINDOW_S:
                times.popleft()
            if len(times) >= self.per_minute:
                return max(1, math.ceil(times[0] + WINDOW_S - now))
            times.append(now)
            return None

    def _forget_idle(self, now: float) -> None:
        self._swept = now
        idle = [k for k, t in self._seen.items() if not t or t[-1] <= now - WINDOW_S]
        for k in idle:
            del self._seen[k]
