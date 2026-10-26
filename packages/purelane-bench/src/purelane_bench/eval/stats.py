"""Statistics for reported numbers (PLAN §9).

- **Cluster bootstrap:** resample whole clusters with replacement (1,000 resamples), so the
  correlated variants of one passage never count as independent evidence.
- **Paired bootstrap:** the same resampled clusters for both methods, giving a CI and a
  two-sided p-value for their difference.
- **Holm correction** within each table family. A difference is significant when its
  Holm-adjusted p-value is below 0.05, which matches its 95% CI excluding 0.

Percentile intervals use nearest-rank indices. Resamples where the statistic is undefined
(``None``, for example an empty slice) are skipped.
"""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Generic, TypeVar

from purelane_bench.rng import seeded_rng

T = TypeVar("T")
N_RESAMPLES = 1000
ALPHA = 0.05

Statistic = Callable[[Sequence[T]], float | None]


@dataclass(frozen=True)
class Item(Generic[T]):
    cluster: str
    value: T


@dataclass(frozen=True)
class PairedResult:
    difference: float
    ci: tuple[float, float]
    p_value: float


def _clusters(items: Sequence[Item[T]]) -> dict[str, list[T]]:
    grouped: defaultdict[str, list[T]] = defaultdict(list)
    for item in items:
        grouped[item.cluster].append(item.value)
    return dict(sorted(grouped.items()))


def _draws(clusters: Sequence[str], n_resamples: int, seed: int) -> list[list[str]]:
    rng = seeded_rng(seed, "cluster-bootstrap")
    return [rng.choices(clusters, k=len(clusters)) for _ in range(n_resamples)]


def bootstrap_distribution(
    items: Sequence[Item[T]], statistic: Statistic[T], *, n_resamples: int = N_RESAMPLES, seed: int
) -> list[float]:
    """The statistic on each cluster resample (undefined resamples skipped)."""
    grouped = _clusters(items)
    out: list[float] = []
    for draw in _draws(list(grouped), n_resamples, seed):
        value = statistic([v for c in draw for v in grouped[c]])
        if value is not None:
            out.append(value)
    return out


def _percentile_ci(dist: Sequence[float], alpha: float) -> tuple[float, float]:
    ordered = sorted(dist)
    n = len(ordered)
    low = ordered[min(n - 1, int(alpha / 2 * n))]
    high = ordered[max(0, math.ceil((1 - alpha / 2) * n) - 1)]
    return low, high


def cluster_bootstrap_ci(
    items: Sequence[Item[T]],
    statistic: Statistic[T],
    *,
    n_resamples: int = N_RESAMPLES,
    alpha: float = ALPHA,
    seed: int,
) -> tuple[float, float] | None:
    dist = bootstrap_distribution(items, statistic, n_resamples=n_resamples, seed=seed)
    return _percentile_ci(dist, alpha) if dist else None


def paired_bootstrap(
    a: Sequence[Item[T]],
    b: Sequence[Item[T]],
    statistic: Statistic[T],
    *,
    n_resamples: int = N_RESAMPLES,
    alpha: float = ALPHA,
    seed: int,
) -> PairedResult:
    """Difference ``statistic(a) - statistic(b)`` over the same items, with its CI and p-value."""
    if len(a) != len(b) or any(x.cluster != y.cluster for x, y in zip(a, b, strict=False)):
        raise ValueError("paired items must align one to one, with the same clusters")
    point_a, point_b = statistic([x.value for x in a]), statistic([x.value for x in b])
    if point_a is None or point_b is None:
        raise ValueError("the statistic is undefined on the full sample")
    ga, gb = _clusters(a), _clusters(b)
    diffs: list[float] = []
    for draw in _draws(list(ga), n_resamples, seed):
        sa = statistic([v for c in draw for v in ga[c]])
        sb = statistic([v for c in draw for v in gb[c]])
        if sa is not None and sb is not None:
            diffs.append(sa - sb)
    below = sum(d <= 0 for d in diffs) / len(diffs)
    above = sum(d >= 0 for d in diffs) / len(diffs)
    return PairedResult(
        difference=point_a - point_b,
        ci=_percentile_ci(diffs, alpha),
        p_value=min(1.0, 2 * min(below, above)),
    )


def holm(p_values: Sequence[float]) -> list[float]:
    """Holm-Bonferroni adjusted p-values, in the input order."""
    m = len(p_values)
    order = sorted(range(m), key=lambda i: p_values[i])
    adjusted = [0.0] * m
    running = 0.0
    for rank, i in enumerate(order):
        running = max(running, min(1.0, (m - rank) * p_values[i]))
        adjusted[i] = running
    return adjusted


def wilson_interval(k: int, n: int, *, z: float = 1.96) -> tuple[float, float] | None:
    """Wilson score interval for k successes in n independent trials (95% by default)."""
    if n == 0:
        return None
    p = k / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return max(0.0, centre - half), min(1.0, centre + half)
