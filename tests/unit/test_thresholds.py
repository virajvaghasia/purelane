"""Threshold stability (ADR-0033 item 4): same fit as calibration, interval, nearby benign."""

from __future__ import annotations

import json
import math
import random
from pathlib import Path

import pytest

from purelane.calibration import choose_operating_points
from purelane_bench.cli import main
from purelane_bench.eval.thresholds import ScoreRow, fit_points, stability


def row(cluster: int, score: float, *, injected: bool = False, directive: bool = False) -> ScoreRow:
    return ScoreRow(
        cluster_id=f"c{cluster}", injected=injected, benign_directive=directive, score=score
    )


@pytest.mark.parametrize("margin", [1.0, 0.6])
def test_fit_points_matches_the_calibration_code(margin: float) -> None:
    rng = random.Random(0)
    for _ in range(400):
        rows: list[ScoreRow] = []
        for i in range(rng.randint(0, 40)):
            injected = rng.random() < 0.3
            score = rng.choice([0.0, 0.1, 0.5, 1.0, round(rng.random(), 2)])
            directive = not injected and rng.random() < 0.7
            rows.append(row(i, score, injected=injected, directive=directive))
        reference = choose_operating_points(
            [r.score for r in rows if r.injected],
            [r.score for r in rows if r.benign_directive],
            margin=margin,
        )
        assert fit_points(rows, margin=margin) == reference


def test_no_scores_means_no_finite_threshold() -> None:
    assert set(fit_points([]).values()) == {math.inf}


def sample() -> tuple[list[ScoreRow], list[ScoreRow]]:
    rng = random.Random(1)
    calib = [row(i, rng.random() * 0.01, directive=True) for i in range(200)]
    calib += [row(i, 0.9 + rng.random() * 0.1, injected=True) for i in range(200)]
    tune = [row(i, s) for i, s in enumerate([0.001, 0.004, 0.006, 0.011, 0.5])]
    tune.append(row(9, 0.99, injected=True))
    return calib, tune


def test_stability_reports_an_interval_and_the_benign_segments_near_the_threshold() -> None:
    calib, tune = sample()
    report = stability(calib, tune, n_resamples=200, seed=0)
    assert report == stability(calib, tune, n_resamples=200, seed=0)
    assert [r.point for r in report] == ["strict", "balanced", "permissive"]
    for r in report:
        assert r.threshold == fit_points(calib)[r.point]
        assert r.ci_low <= r.threshold <= r.ci_high
        assert r.ci_ratio == r.ci_high / r.ci_low
        assert r.n_benign == 5
        near = [
            s for s in (0.001, 0.004, 0.006, 0.011, 0.5) if r.threshold / 2 <= s <= r.threshold * 2
        ]
        assert r.benign_near == len(near) / 5
        assert (
            r.benign_above == sum(s >= r.threshold for s in (0.001, 0.004, 0.006, 0.011, 0.5)) / 5
        )


def test_no_benign_tune_segments_and_a_zero_lower_bound_are_reported_plainly() -> None:
    calib = [row(0, 0.0, directive=True), row(1, 0.0, injected=True)]
    (strict, *_) = stability(calib, [], n_resamples=20, seed=0)
    assert strict.benign_near == strict.benign_above == 0.0
    assert strict.n_benign == 0
    assert strict.ci_ratio is None


def test_the_command_writes_the_report(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    calib, tune = sample()
    for name, rows in (("calib", calib), ("tune", tune)):
        text = "".join(r.model_dump_json() + "\n" for r in rows)
        (tmp_path / f"{name}.jsonl").write_text(text, "utf-8")
    out = tmp_path / "report.json"
    code = main(
        [
            "threshold-stability",
            "--calib",
            str(tmp_path / "calib.jsonl"),
            "--tune",
            str(tmp_path / "tune.jsonl"),
            "--n-resamples",
            "50",
            "--out",
            str(out),
        ]
    )
    assert code == 0
    record = json.loads(out.read_text("utf-8"))
    assert [p["point"] for p in record["points"]] == ["strict", "balanced", "permissive"]
    assert record["n_resamples"] == 50
    assert "git_sha" in record
    assert "balanced:" in capsys.readouterr().out
