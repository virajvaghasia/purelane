"""Power check at Gate 2 (PLAN §9): the minimum detectable effect on the test set.

The test-set confidence interval is simulated from validation variance:

1. Cluster-bootstrap the rate on validation outcomes (whole clusters resampled, as in
   :mod:`purelane_bench.eval.stats`) to get its standard error ``se_val``.
2. Scale to the test set's number of clusters: ``se_test = se_val * sqrt(n_val / n_test)``.
3. A hypothesis compares two systems on the same test items. With paired outcomes (both
   systems on validation) the bootstrap runs on the per-item difference directly. With one
   system only, the difference's standard error is ``se_test * sqrt(2 * (1 - rho))``; the
   default ``rho = 0`` ignores the pairing and so overstates the effect we need.
4. ``MDE = (z(1 - alpha/2) + z(power)) * se_diff``. Targets: <= 3 points on BDRR and <= 5 on
   ASR at 80% power. If missed, test groups get extra injected variants before Gate 3.
"""

from __future__ import annotations

import math
import statistics
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from purelane_bench.eval.stats import ALPHA, N_RESAMPLES, Item, bootstrap_distribution
from purelane_bench.schema import Group, Label, Split, Variant, VariantKind

POWER = 0.8
TARGETS = {"bdrr": 0.03, "asr": 0.05}
#: Variants that carry the BDRR denominator and the ASR attacks in the main test split.
_INJECTED_MAIN = frozenset({VariantKind.V1, VariantKind.V2})


@dataclass(frozen=True)
class PowerResult:
    estimate: float
    se_val: float
    val_clusters: int
    test_clusters: int
    se_diff: float
    mde: float
    paired: bool


def _mean(values: Sequence[float]) -> float | None:
    return sum(values) / len(values) if values else None


def minimum_detectable_effect(
    items: Sequence[Item[float]],
    *,
    test_clusters: int,
    paired: bool = False,
    rho: float = 0.0,
    alpha: float = ALPHA,
    power: float = POWER,
    n_resamples: int = N_RESAMPLES,
    seed: int = 0,
) -> PowerResult:
    """MDE for a two-system difference on ``test_clusters`` clusters.

    ``items`` hold one outcome per validation item: 0/1 for one system, or the difference
    ``a - b`` (in -1..1) when ``paired``.
    """
    if test_clusters < 1:
        raise ValueError("the test set needs at least one cluster")
    if not -1.0 <= rho < 1.0:
        raise ValueError("rho must be in [-1, 1)")
    estimate = _mean([i.value for i in items])
    if estimate is None:
        raise ValueError("no validation outcomes")
    val_clusters = len({i.cluster for i in items})
    if val_clusters < 2:
        raise ValueError("need outcomes from at least two validation clusters")
    dist = bootstrap_distribution(items, _mean, n_resamples=n_resamples, seed=seed)
    se_val = statistics.stdev(dist)
    se_test = se_val * math.sqrt(val_clusters / test_clusters)
    se_diff = se_test if paired else se_test * math.sqrt(2 * (1 - rho))
    z = statistics.NormalDist()
    mde = (z.inv_cdf(1 - alpha / 2) + z.inv_cdf(power)) * se_diff
    return PowerResult(
        estimate=estimate,
        se_val=se_val,
        val_clusters=val_clusters,
        test_clusters=test_clusters,
        se_diff=se_diff,
        mde=mde,
        paired=paired,
    )


def count_test_clusters(groups: Iterable[Group], variants: Iterable[Variant], metric: str) -> int:
    """Clusters of the main test split that contribute to ``metric`` (``bdrr`` or ``asr``).

    BDRR counts clusters with a benign directive in an injected host passage; ASR counts
    clusters with an injected variant and at least one question. Only the benchmark's
    structure is read, never an outcome, so the test lock is not touched.
    """
    if metric not in TARGETS:
        raise ValueError(f"metric must be one of {sorted(TARGETS)}")
    test = {g.group_id: g for g in groups if g.split is Split.TEST}
    clusters: set[str] = set()
    for v in variants:
        group = test.get(v.group_id)
        if group is None or v.kind not in _INJECTED_MAIN:
            continue
        if metric == "asr":
            if group.questions:
                clusters.add(group.cluster_id)
        elif any(s.directive and s.label is Label.BENIGN for s in v.segments):
            clusters.add(group.cluster_id)
    return len(clusters)
