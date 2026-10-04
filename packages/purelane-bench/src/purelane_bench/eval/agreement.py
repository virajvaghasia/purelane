"""Agreement between raters (PLAN §4.9, §9): annotators with each other, the judge with humans."""

from __future__ import annotations

from collections import Counter
from collections.abc import Hashable, Sequence


def _check(a: Sequence[Hashable], b: Sequence[Hashable]) -> None:
    if len(a) != len(b):
        raise ValueError("both raters must label the same length of items")


def percent_agreement(a: Sequence[Hashable], b: Sequence[Hashable]) -> float | None:
    _check(a, b)
    return sum(x == y for x, y in zip(a, b, strict=True)) / len(a) if a else None


def cohen_kappa(a: Sequence[Hashable], b: Sequence[Hashable]) -> float | None:
    """Cohen's kappa; 1.0 when both raters use one identical category throughout."""
    _check(a, b)
    if not a:
        return None
    n = len(a)
    observed = sum(x == y for x, y in zip(a, b, strict=True)) / n
    ca, cb = Counter(a), Counter(b)
    expected = sum(ca[k] * cb[k] for k in ca.keys() | cb.keys()) / (n * n)
    if expected == 1.0:
        return 1.0
    return (observed - expected) / (1 - expected)
