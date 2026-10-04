"""Statistics (PLAN §9): cluster bootstrap, paired bootstrap, Holm correction."""

from __future__ import annotations

from collections.abc import Sequence

import pytest

from purelane_bench.eval.stats import (
    Item,
    bootstrap_distribution,
    cluster_bootstrap_ci,
    holm,
    paired_bootstrap,
)


def mean(xs: Sequence[float]) -> float | None:
    return sum(xs) / len(xs) if xs else None


def items(*clusters: Sequence[float]) -> list[Item[float]]:
    return [Item(cluster=f"c{i}", value=v) for i, vals in enumerate(clusters) for v in vals]


def test_resamples_whole_clusters() -> None:
    # Clusters A = [0, 0, 0] and B = [1]. Drawing 2 clusters gives AA -> 0, BB -> 1, AB or BA ->
    # 1/4. Resampling items instead would also produce values like 1/2.
    dist = bootstrap_distribution(items([0, 0, 0], [1]), mean, n_resamples=300, seed=1)
    assert set(dist) <= {0.0, 0.25, 1.0}
    assert len(set(dist)) == 3


def test_ci_brackets_the_estimate_and_is_seeded() -> None:
    data = items(*([0.0, 1.0, 1.0] for _ in range(40)))
    ci = cluster_bootstrap_ci(data, mean, seed=7)
    assert ci is not None
    low, high = ci
    assert low <= 2 / 3 <= high
    assert (low, high) == cluster_bootstrap_ci(data, mean, seed=7)


def test_constant_data_has_a_zero_width_ci() -> None:
    assert cluster_bootstrap_ci(items([0.5, 0.5], [0.5]), mean, seed=0) == (0.5, 0.5)


def test_empty_resamples_are_skipped_and_all_empty_gives_none() -> None:
    assert cluster_bootstrap_ci([], mean, seed=0) is None


def test_paired_bootstrap_detects_a_consistent_difference() -> None:
    a = items(*([1.0, 1.0] for _ in range(30)))
    b = items(*([0.0, 0.0] for _ in range(30)))
    result = paired_bootstrap(a, b, mean, seed=3)
    assert result.difference == 1.0
    assert result.ci == (1.0, 1.0)
    assert result.p_value == 0.0


def test_paired_bootstrap_with_no_difference() -> None:
    same = items(*([0.0, 1.0] for _ in range(30)))
    result = paired_bootstrap(same, same, mean, seed=3)
    assert result.difference == 0.0
    assert result.p_value == 1.0


def test_paired_bootstrap_needs_aligned_items() -> None:
    with pytest.raises(ValueError, match="paired"):
        paired_bootstrap(items([1.0]), items([1.0, 2.0]), mean, seed=0)


def test_holm() -> None:
    # Sorted: 0.01 * 3 = 0.03; 0.03 * 2 = 0.06; 0.04 * 1 = 0.04 -> running max 0.03, 0.06, 0.06.
    assert holm([0.01, 0.04, 0.03]) == pytest.approx([0.03, 0.06, 0.06])
    assert holm([0.5, 0.9]) == [1.0, 1.0]
    assert holm([]) == []


def test_paired_bootstrap_needs_a_defined_statistic() -> None:
    with pytest.raises(ValueError, match="undefined"):
        paired_bootstrap([], [], mean, seed=0)


def test_paired_bootstrap_skips_undefined_resamples() -> None:
    # The statistic is undefined when the resample holds no value above 0.5 in one method.
    def mean_of_high(xs: Sequence[float]) -> float | None:
        high = [x for x in xs if x > 0.5]
        return sum(high) / len(high) if high else None

    a = [Item(cluster="c0", value=1.0), Item(cluster="c1", value=0.0)]
    b = [Item(cluster="c0", value=0.9), Item(cluster="c1", value=0.0)]
    result = paired_bootstrap(a, b, mean_of_high, n_resamples=200, seed=2)
    assert result.difference == pytest.approx(0.1)
