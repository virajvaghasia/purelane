"""The pre-registered hypothesis tests (`research/final/hypotheses.md` §4-5).

Each system is one defense, or several seeds of one recipe. Its outcome per item (a benign
directive for BDRR, an attacked instance for ASR-strict) is the mean over its seeds, so seeds
are averaged inside every bootstrap resample. A test compares two systems on the same items:
the item value is ``A - B``, resampled by whole cluster (``docs/metrics.md``).

- **Superiority** (a2, b, c): the difference, its two-sided 95% CI (reported for every test)
  and p-value (2 x the smaller tail). "Holds" means the Holm-adjusted p is below 0.05 and the
  sign is the one the hypothesis states.
- **Non-inferiority** (a1): the one-sided 95% upper bound of ``A - B`` and
  ``p = P(A - B >= margin)`` over resamples. "Holds" means the Holm-adjusted p is below 0.05,
  which is the upper bound staying under the margin.

Holm runs across every test of the family at once.

An instance a defense failed on (its retry failed too) has no outcome for that defense; it is
excluded and counted, as the pipeline's error budget allows (``docs/pipeline_contracts.md``).
A paired test keeps the items every seed of both systems has and reports how many it dropped
(``n_unpaired``).
"""

from __future__ import annotations

import math
from collections.abc import Hashable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Literal, TypeVar

from purelane_bench.eval.stats import (
    ALPHA,
    N_RESAMPLES,
    Item,
    bootstrap_distribution,
    holm,
    percentile_ci,
)

K = TypeVar("K", bound=Hashable)
Kind = Literal["superiority", "non_inferiority"]


@dataclass(frozen=True)
class TestResult:
    name: str
    metric: str
    a: str
    b: str
    kind: Kind
    expect: Literal["lower", "higher"]
    margin: float
    n_items: int
    n_clusters: int
    rate_a: float
    rate_b: float
    difference: float
    ci: tuple[float, float]
    upper_one_sided: float | None
    p_value: float
    p_holm: float = math.nan
    holds: bool = False
    n_unpaired: int = 0


def seed_mean(seeds: Sequence[Mapping[K, tuple[str, bool]]]) -> dict[K, tuple[str, float]]:
    """Per item: its cluster and the mean outcome over the seeds (all seeds must cover the
    same items)."""
    if not seeds:
        raise ValueError("a system needs at least one seed")
    keys = seeds[0].keys()
    for s in seeds[1:]:
        if s.keys() != keys:
            raise ValueError("the seeds of one system cover different items")
    return {
        k: (seeds[0][k][0], sum(float(s[k][1]) for s in seeds) / len(seeds))
        for k in sorted(keys, key=str)
    }


def paired_systems(
    a: Sequence[Mapping[K, tuple[str, bool]]], b: Sequence[Mapping[K, tuple[str, bool]]]
) -> tuple[dict[K, tuple[str, float]], dict[K, tuple[str, float]], int]:
    """Seed means of A and B over the items every seed of both has, and the number of items
    some seed has but not all (failed instances)."""
    every = [*a, *b]
    if not a or not b:
        raise ValueError("a system needs at least one seed")
    common = set(every[0]).intersection(*every[1:])
    seen = set(every[0]).union(*every[1:])

    def keep(seeds: Sequence[Mapping[K, tuple[str, bool]]]) -> dict[K, tuple[str, float]]:
        return seed_mean([{k: v for k, v in s.items() if k in common} for s in seeds])

    return keep(a), keep(b), len(seen - common)


def _mean(values: Sequence[float]) -> float | None:
    return sum(values) / len(values) if values else None


def compare(
    name: str,
    metric: str,
    a: tuple[str, Mapping[K, tuple[str, float]]],
    b: tuple[str, Mapping[K, tuple[str, float]]],
    *,
    kind: Kind = "superiority",
    expect: Literal["lower", "higher"] = "lower",
    margin: float = 0.0,
    n_resamples: int = N_RESAMPLES,
    seed: int = 0,
) -> TestResult:
    """One paired test of system A against system B (item value ``A - B``)."""
    (name_a, out_a), (name_b, out_b) = a, b
    if out_a.keys() != out_b.keys():
        raise ValueError(
            f"{name}: {name_a} and {name_b} cover different items ({len(out_a)} vs {len(out_b)})"
        )
    if not out_a:
        raise ValueError(f"{name}: no items")
    keys = sorted(out_a, key=str)
    items = [Item(out_a[k][0], out_a[k][1] - out_b[k][1]) for k in keys]
    diff = sum(i.value for i in items) / len(items)
    dist = bootstrap_distribution(items, _mean, n_resamples=n_resamples, seed=seed)
    ci = percentile_ci(dist, ALPHA)
    upper: float | None = None
    if kind == "non_inferiority":
        ordered = sorted(dist)
        upper = ordered[max(0, math.ceil((1 - ALPHA) * len(ordered)) - 1)]
        p = sum(d >= margin for d in dist) / len(dist)
    else:
        p = min(1.0, 2 * min(sum(d <= 0 for d in dist), sum(d >= 0 for d in dist)) / len(dist))
    return TestResult(
        name=name,
        metric=metric,
        a=name_a,
        b=name_b,
        kind=kind,
        expect=expect,
        margin=margin,
        n_items=len(items),
        n_clusters=len({i.cluster for i in items}),
        rate_a=sum(out_a[k][1] for k in keys) / len(keys),
        rate_b=sum(out_b[k][1] for k in keys) / len(keys),
        difference=diff,
        ci=ci,
        upper_one_sided=upper,
        p_value=p,
    )


def format_p(p: float, n_resamples: int, family: int = 1) -> str:
    """A bootstrap p for display. The two-sided p is twice a share of the resamples, so 0 only
    says it is below ``2/n``; after Holm over ``family`` tests the bound is ``2 * family / n``."""
    return f"< {2 * family / n_resamples:.4g}" if p <= 0 else f"{p:.4f}"


def apply_holm(results: Sequence[TestResult]) -> list[TestResult]:
    """Holm across the family; sets ``p_holm`` and ``holds`` on each test."""
    adjusted = holm([r.p_value for r in results])
    out: list[TestResult] = []
    for r, p in zip(results, adjusted, strict=True):
        significant = p < ALPHA
        if r.kind == "non_inferiority":
            holds = significant
        else:
            holds = significant and (r.difference < 0 if r.expect == "lower" else r.difference > 0)
        out.append(replace(r, p_holm=p, holds=holds))
    return out
