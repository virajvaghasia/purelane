"""An exact, size-bounded cache of segment scores by passage content.

Scoring is a function of the passage text, the scorer (name and version) and the mode, so a
passage seen before can reuse its scores instead of rerunning the model. The key is a SHA-256
digest of those, so the cache holds no passage text. Thresholds, operating points and the
action are applied after scoring, so a request that changes them still reuses the cache.

The least recently used entry is dropped when the cache is full. Only completed scorings are
stored: a scorer error is raised and nothing is cached, so the sanitizer still fails closed.
Safe to share between threads.
"""

from __future__ import annotations

import hashlib
import threading
from collections import OrderedDict
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Sequence

    from purelane.sanitize import SegmentScore


def cache_key(passage: str, model: str, mode: str) -> bytes:
    """The digest of everything that decides a passage's scores."""
    h = hashlib.sha256()
    for part in (model, mode, passage):
        data = part.encode("utf-8", "surrogatepass")
        h.update(len(data).to_bytes(8, "big"))
        h.update(data)
    return h.digest()


class ScoreCache:
    def __init__(self, max_entries: int) -> None:
        if max_entries < 1:
            raise ValueError("max_entries must be at least 1; pass no cache to turn it off")
        self.max_entries = max_entries
        self.hits = 0
        self.misses = 0
        self._entries: OrderedDict[bytes, tuple[SegmentScore, ...]] = OrderedDict()
        self._lock = threading.Lock()

    def __len__(self) -> int:
        with self._lock:
            return len(self._entries)

    def clear(self) -> None:
        """Drops every entry and zeroes the counts."""
        with self._lock:
            self._entries.clear()
            self.hits = self.misses = 0

    def get(self, key: bytes) -> tuple[SegmentScore, ...] | None:
        with self._lock:
            found = self._entries.get(key)
            if found is None:
                self.misses += 1
            else:
                self.hits += 1
                self._entries.move_to_end(key)
            return found

    def put(self, key: bytes, scores: Sequence[SegmentScore]) -> None:
        with self._lock:
            self._entries[key] = tuple(scores)
            self._entries.move_to_end(key)
            while len(self._entries) > self.max_entries:
                self._entries.popitem(last=False)
