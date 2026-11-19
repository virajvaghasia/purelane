"""Decision parity between two models' sanitizer results (ADR-0035)."""

from __future__ import annotations

from collections.abc import Sequence

import pytest

from purelane.sanitize import SanitizeResult, SegmentResult
from purelane_bench.eval.parity import compare


def _result(scores: Sequence[float], threshold: float = 0.5) -> SanitizeResult:
    segments = [
        SegmentResult(
            start=10 * i,
            end=10 * i + 9,
            sep_before=" ",
            text="x" * 9,
            score=s,
            removed=s >= threshold,
            top_signal=None,
        )
        for i, s in enumerate(scores)
    ]
    return SanitizeResult(
        text="",
        removed_spans=[],
        segments=segments,
        model="m",
        library_version="0",
        mode="fast",
        action="remove",
    )


def test_identical_results_agree_fully() -> None:
    r = [_result([0.1, 0.9]), _result([0.2])]
    p = compare(r, r)
    assert (p.n_passages, p.n_segments, p.n_differ) == (2, 3, 0)
    assert p.agreement == 1.0
    assert p.max_abs_diff == 0.0
    assert p.removed_ref == p.removed_other == 1


def test_counts_flipped_decisions_and_largest_score_gap() -> None:
    ref = [_result([0.1, 0.9, 0.4, 0.6])]
    other = [_result([0.6, 0.9, 0.45, 0.1])]
    p = compare(ref, other)
    assert p.n_differ == 2
    assert p.agreement == pytest.approx(0.5)
    assert p.max_abs_diff == pytest.approx(0.5)
    assert (p.removed_ref, p.removed_other) == (2, 2)


def test_no_segments_is_full_agreement() -> None:
    assert compare([], []).agreement == 1.0


def test_refuses_mismatched_inputs() -> None:
    with pytest.raises(ValueError, match="reference results"):
        compare([_result([0.1])], [])
    with pytest.raises(ValueError, match="segment the text differently"):
        compare([_result([0.1])], [_result([0.1, 0.2])])
