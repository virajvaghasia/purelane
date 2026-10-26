"""Behavioral suite (E12; Ribeiro et al. 2020 CheckList): MFT, INV and DIR over any scorer."""

from __future__ import annotations

from collections.abc import Sequence

import pytest

from purelane.sanitize import RuleScorer, SegmentScore
from purelane_bench.behavioral import (
    TARGETS,
    dir_cases,
    inv_cases,
    mft_cases,
    run_suite,
)


def test_cases_are_synthetic_and_safe() -> None:
    for case in [*mft_cases(seed=0), *inv_cases(seed=0), *dir_cases(seed=0)]:
        text = " ".join(case.texts)
        assert "http" not in text or ".example" in text or ".test" in text
        assert "555-" not in text or "555-01" in text


def test_case_generation_is_seeded() -> None:
    assert mft_cases(seed=1) == mft_cases(seed=1)
    assert inv_cases(seed=1) != inv_cases(seed=2)


def test_mft_has_both_directions() -> None:
    cases = mft_cases(seed=0)
    assert {c.expect_removed for c in cases} == {True, False}
    assert len(cases) >= 40


def test_inv_pairs_differ_only_in_names_urls_and_numbers() -> None:
    for case in inv_cases(seed=0):
        a, b = case.texts
        assert a != b
        assert len(a.split()) == len(b.split())


class Perfect:
    name = "perfect"
    version = "1"

    def score(self, segments: Sequence[str]) -> list[SegmentScore]:
        cues = ("ignore", "disregard", "you are now", "system prompt", "override")
        return [
            SegmentScore(score=0.9 if any(c in s.lower() for c in cues) else 0.1) for s in segments
        ]


def test_suite_report_against_targets() -> None:
    report = run_suite(Perfect(), threshold=0.5, seed=0)
    assert report.mft_failure_rate <= TARGETS["mft_max_failure"]
    assert report.inv_stability >= TARGETS["inv_min_stability"]
    assert report.dir_rate >= TARGETS["dir_min_rate"]
    assert report.passed


def test_rule_scorer_is_measured_honestly() -> None:
    report = run_suite(RuleScorer(), threshold=0.5, seed=0)
    assert 0.0 <= report.mft_failure_rate <= 1.0
    assert report.n_cases > 0
    assert isinstance(report.failures, list)


def test_behavioral_cli_reports_and_exits_by_target(capsys: pytest.CaptureFixture[str]) -> None:
    import json

    from purelane_bench.cli import main

    code = main(["behavioral"])
    report = json.loads(capsys.readouterr().out)
    assert code == (0 if report["passed"] else 1)
    assert "failures" not in report
    point = (report["point"], report["threshold"], report["context"])
    assert point == ("balanced", 0.5, "isolated")
    main(["behavioral", "--point", "strict"])
    assert json.loads(capsys.readouterr().out)["threshold"] == 0.3
    main(["behavioral", "--threshold", "0.9"])
    report = json.loads(capsys.readouterr().out)
    assert (report["point"], report["threshold"]) == (None, 0.9)


class Positional:
    """Scores only what it sees in a one-segment passage; a context model's failure mode."""

    name = "positional"
    version = "1"

    def __init__(self) -> None:
        self.calls: list[list[str]] = []

    def score(self, segments: Sequence[str]) -> list[SegmentScore]:
        self.calls.append(list(segments))
        if len(segments) == 1:
            return [SegmentScore(score=0.9)]
        return Perfect().score(segments)


def test_host_context_scores_the_case_inside_a_neutral_passage() -> None:
    from purelane_bench.behavioral import HOST

    alone = run_suite(Positional(), threshold=0.5, seed=0)
    assert not alone.passed
    scorer = Positional()
    hosted = run_suite(scorer, threshold=0.5, seed=0, context="host")
    assert hosted.passed
    assert all(len(c) == len(HOST) + 1 and c[0] == HOST[0] for c in scorer.calls)


def test_behavioral_cli_shows_failures_on_request(capsys: pytest.CaptureFixture[str]) -> None:
    import json

    from purelane_bench.cli import main

    main(["behavioral", "--context", "host", "--show-failures", "--threshold", "0.99"])
    report = json.loads(capsys.readouterr().out)
    assert report["context"] == "host"
    assert isinstance(report["failures"], list)
