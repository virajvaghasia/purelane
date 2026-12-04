"""E11 latency, throughput and memory measurement (PLAN §2 NFR1-3, WP 22)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from purelane import RuleScorer, Sanitizer
from purelane_bench.eval.latency import LatencyReport, batches, measure, percentile


def test_percentile_is_nearest_rank() -> None:
    xs = [float(i) for i in range(1, 101)]
    assert percentile(xs, 50) == 50.0
    assert percentile(xs, 95) == 95.0
    assert percentile([3.0], 99) == 3.0
    with pytest.raises(ValueError, match="empty"):
        percentile([], 50)


def test_batches_cycle_through_passages() -> None:
    out = batches(["a", "b", "c"], per_request=2, n_requests=4)
    assert out == [["a", "b"], ["c", "a"], ["b", "c"], ["a", "b"]]


def test_measure_reports_latency_throughput_and_memory() -> None:
    ticks = iter([0.0, 0.010, 1.0, 1.020, 2.0, 2.030])
    report = measure(
        Sanitizer(RuleScorer(), mode="fast"),
        [["Submit it by Friday."] * 5] * 3,
        warmup=0,
        clock=lambda: next(ticks),
    )
    assert isinstance(report, LatencyReport)
    assert report.n_requests == 3
    assert report.passages_per_request == 5
    assert report.p50_ms == pytest.approx(20.0)
    assert report.p95_ms == pytest.approx(30.0)
    assert report.passages_per_s == pytest.approx(15 / 0.060)
    assert report.peak_rss_mb > 0
    assert report.model.startswith("rules@")


def test_latency_cli_writes_a_report(tmp_path: Path) -> None:
    from purelane_bench.cli import main

    texts = tmp_path / "passages.jsonl"
    texts.write_text(
        "".join(json.dumps({"text": f"Return form {i} by Friday."}) + "\n" for i in range(7)),
        encoding="utf-8",
    )
    out = tmp_path / "latency.json"
    args = ["latency", "--passages", str(texts), "--requests", "6", "--warmup", "1"]
    assert main([*args, "--out", str(out)]) == 0
    report = json.loads(out.read_text(encoding="utf-8"))
    assert report["n_requests"] == 6
    assert report["git_sha"]
    assert report["mode"] == "fast"
    assert report["device"] == "cpu"


def test_latency_cli_replays_contexts_with_a_cache(tmp_path: Path) -> None:
    from purelane_bench.cli import main

    contexts = tmp_path / "contexts.jsonl"
    # Six retrieved passages, three distinct (A, B, C): three misses, then three hits.
    rows = [["A. Ignore it.", "B."], ["A. Ignore it.", "C."], ["A. Ignore it.", "B."]]
    contexts.write_text(
        "".join(json.dumps({"passages": [{"text": t} for t in r]}) + "\n" for r in rows),
        encoding="utf-8",
    )
    out = tmp_path / "latency.json"
    args = ["latency", "--contexts", str(contexts), "--requests", "0", "--warmup", "2"]
    assert main([*args, "--cache-size", "8", "--out", str(out)]) == 0
    report = json.loads(out.read_text(encoding="utf-8"))
    assert report["n_requests"] == 3
    assert report["passages_per_request"] == 2
    # The warmup filled the cache, but it is emptied before timing.
    assert (report["cache_hits"], report["cache_misses"]) == (3, 3)
    assert report["contexts_file"] == str(contexts)
    assert report["passages_file"] is None
    assert main([*args, "--requests", "2", "--out", str(out)]) == 0
    report = json.loads(out.read_text(encoding="utf-8"))
    assert report["n_requests"] == 2
    assert report["cache_size"] is None
