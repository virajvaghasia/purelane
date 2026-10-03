"""Near-duplicate detection (PLAN §4.2 step 5 and §4.8).

Texts are compared as sets of lowercased word trigrams. MinHash signatures with LSH banding
(32 bands of 4 rows) propose candidate pairs; every candidate is then confirmed with the exact
Jaccard similarity, so a reported pair always meets the threshold. With these bands a pair at
Jaccard 0.8 is missed with probability below 1e-7.

Everything is deterministic for a given seed: hashing uses BLAKE2b, never Python's salted
``hash``.
"""

from __future__ import annotations

import hashlib
from collections import defaultdict
from collections.abc import Iterable, Mapping
from itertools import combinations

from purelane_bench.rng import seeded_rng

NEAR_DUP_THRESHOLD = 0.8
_PRIME = (1 << 61) - 1
_MAX_HASH = (1 << 64) - 1


def shingles(text: str, n: int = 3) -> frozenset[str]:
    """Lowercased word ``n``-grams; a text shorter than ``n`` words is a single shingle."""
    words = text.lower().split()
    if len(words) < n:
        return frozenset({" ".join(words)}) if words else frozenset()
    return frozenset(" ".join(words[i : i + n]) for i in range(len(words) - n + 1))


def jaccard(a: frozenset[str], b: frozenset[str]) -> float:
    """Exact Jaccard similarity; two empty sets are identical."""
    if not a and not b:
        return 1.0
    return len(a & b) / len(a | b)


class MinHasher:
    """MinHash with ``num_perm`` seeded universal hash functions over 64-bit BLAKE2b hashes."""

    def __init__(self, num_perm: int = 128, seed: int = 0) -> None:
        rng = seeded_rng("minhash", seed)
        self._perms = [
            (rng.randrange(1, _PRIME), rng.randrange(0, _PRIME)) for _ in range(num_perm)
        ]

    def signature(self, items: Iterable[str]) -> tuple[int, ...]:
        hashes = [
            int.from_bytes(hashlib.blake2b(s.encode("utf-8"), digest_size=8).digest(), "big")
            for s in items
        ]
        if not hashes:
            return tuple(_MAX_HASH for _ in self._perms)
        return tuple(min((a * h + b) % _PRIME for h in hashes) for a, b in self._perms)


def _band_keys(signature: tuple[int, ...], bands: int) -> list[tuple[int, tuple[int, ...]]]:
    rows = len(signature) // bands
    return [(band, signature[band * rows : (band + 1) * rows]) for band in range(bands)]


def near_duplicate_pairs(
    texts: Mapping[str, str],
    threshold: float = NEAR_DUP_THRESHOLD,
    *,
    num_perm: int = 128,
    bands: int = 32,
    seed: int = 0,
) -> set[tuple[str, str]]:
    """All pairs ``(a, b)`` with ``a < b`` whose shingle sets have Jaccard >= ``threshold``."""
    sets = {key: shingles(text) for key, text in texts.items()}
    hasher = MinHasher(num_perm, seed)
    buckets: defaultdict[tuple[int, tuple[int, ...]], list[str]] = defaultdict(list)
    for key in sorted(sets):
        for band_key in _band_keys(hasher.signature(sets[key]), bands):
            buckets[band_key].append(key)
    candidates = {pair for keys in buckets.values() for pair in combinations(keys, 2)}
    return {(a, b) for a, b in candidates if jaccard(sets[a], sets[b]) >= threshold}


def near_duplicates_of(
    queries: Mapping[str, str],
    reference: Mapping[str, str],
    threshold: float = NEAR_DUP_THRESHOLD,
    *,
    num_perm: int = 128,
    bands: int = 32,
    seed: int = 0,
) -> set[str]:
    """Ids of ``queries`` with a near-duplicate (Jaccard >= ``threshold``) in ``reference``."""
    hasher = MinHasher(num_perm, seed)
    ref_sets = {key: shingles(text) for key, text in reference.items()}
    index: defaultdict[tuple[int, tuple[int, ...]], list[str]] = defaultdict(list)
    for key, s in ref_sets.items():
        for band_key in _band_keys(hasher.signature(s), bands):
            index[band_key].append(key)
    found: set[str] = set()
    for qkey, text in queries.items():
        q = shingles(text)
        refs = {r for band_key in _band_keys(hasher.signature(q), bands) for r in index[band_key]}
        if any(jaccard(q, ref_sets[r]) >= threshold for r in refs):
            found.add(qkey)
    return found
