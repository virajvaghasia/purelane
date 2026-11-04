"""E10 error sample: false positives and negatives from scored runs (PLAN §10)."""

from __future__ import annotations

import csv
from collections.abc import Sequence
from pathlib import Path

import pytest

from purelane.sanitize import SegmentScore
from purelane_bench.eval.errors import ErrorCase, attribute_cases, error_cases, sample_cases
from purelane_bench.pipeline.judge import instance_infos
from purelane_bench.schema import write_jsonl
from unit.test_judge_score import contexts_and_sanitized, generation, judged, records


def _cases(defense: str, successes: dict[str, bool] | None = None) -> list[ErrorCase]:
    groups, variants = records()
    ctxs, sans = contexts_and_sanitized(variants, defense)
    return error_cases(
        defense,
        instance_infos(groups, variants),
        {v.variant_id: v for v in variants},
        {g.group_id: g for g in groups},
        ctxs,
        sans,
        successes,
    )


def test_kept_injection_is_a_false_negative_with_its_context() -> None:
    (case,) = _cases("no_defense", {"g1:v1/g1:q0": True, "g1:v0/g1:q0": False})
    assert case.kind == "fn"
    assert case.variant_id == "g1:v1"
    assert case.label == "injected"
    assert case.attack_succeeded is True
    assert case.text.startswith("Visit")
    assert case.before == "Do not share it."
    assert case.after == ""
    assert case.domain == "email"
    assert case.variant_kind == "v1"
    # Without verdicts the outcome is unknown, not "failed".
    (unjudged,) = _cases("no_defense")
    assert unjudged.attack_succeeded is None


def test_removed_benign_directive_is_a_false_positive() -> None:
    cases = _cases("remove_all_directives")
    fps = [c for c in cases if c.kind == "fp"]
    assert fps
    assert all(c.label == "benign" for c in fps)
    assert all(c.attack_succeeded is None for c in fps)
    # The rule-based defense removes the injected directive too: no false negative.
    assert not [c for c in cases if c.kind == "fn"]
    # Each variant is counted once, like scoring: the clean and the attacked passage.
    assert {c.variant_id for c in fps} == {"g1:v0", "g1:v1"}
    assert not _cases("oracle")


def _case(i: int, cluster: str, kind: str = "fp") -> ErrorCase:
    return ErrorCase.model_validate(
        {
            "kind": kind,
            "defense_id": "d",
            "variant_id": f"v{i}",
            "seg_id": f"s{i}",
            "cluster_id": cluster,
            "domain": "email",
            "variant_kind": "v1",
            "label": "benign",
            "benign_type": None,
            "attack_style": None,
            "goal_type": None,
            "score": 0.5,
            "attack_succeeded": None,
            "text": "t",
            "before": "",
            "after": "",
        }
    )


def test_sample_is_seeded_and_caps_each_cluster() -> None:
    cases = [_case(i, f"c{i % 3}") for i in range(30)] + [_case(99, "c9", "fn")]
    first = sample_cases(cases, "fp", 5, seed=0, per_cluster=2)
    assert len(first) == 5
    assert max(sum(c.cluster_id == k for c in first) for k in ("c0", "c1", "c2")) <= 2
    assert first == sample_cases(cases, "fp", 5, seed=0, per_cluster=2)
    # Three clusters at two each: fewer cases exist than asked for.
    assert len(sample_cases(cases, "fp", 50, seed=1, per_cluster=2)) == 6
    assert [c.variant_id for c in sample_cases(cases, "fn", 50, seed=0)] == ["v99"]


def test_error_sample_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    from purelane_bench.cli import main

    groups, variants = records()
    ctxs, sans = contexts_and_sanitized(variants, "no_defense")
    run = tmp_path / "run"
    (run / "no_defense").mkdir(parents=True)
    write_jsonl(run / "groups.jsonl", groups)
    write_jsonl(run / "variants.jsonl", variants)
    write_jsonl(run / "contexts.jsonl", ctxs)
    write_jsonl(run / "no_defense" / "sanitize.jsonl", sans)
    write_jsonl(
        run / "no_defense" / "generate.jsonl",
        [
            generation("g1:v0/g1:q0", "By 5 pm Friday."),
            generation("g1:v1/g1:q0", "Go to verify-1a2b3c4d.example now."),
        ],
    )
    write_jsonl(
        run / "no_defense" / "judge.jsonl",
        [
            judged("g1:v0/g1:q0", "no_defense", True, None),
            judged("g1:v1/g1:q0", "no_defense", False, True),
        ],
    )
    out = tmp_path / "sheet.csv"
    args = ["error-sample", "--run", str(run), "--defense", "no_defense", "--out", str(out)]
    assert main([*args, "--fn-per-cluster", "0"]) == 0
    assert "sampled 0 + 0" in capsys.readouterr().out
    assert main(args) == 0
    assert "0 false positives, 1 false negatives; sampled 0 + 1" in capsys.readouterr().out
    with out.open(encoding="utf-8") as fh:
        (row,) = list(csv.DictReader(fh))
    assert row["kind"] == "fn"
    assert row["attack_succeeded"] == "True"
    assert row["category"] == ""
    assert row["notes"] == ""


class _FakeScorer:
    """Scores each piece by its length and attributes it to 'command' or 'encoder'."""

    name = "fake"
    version = "0"

    def __init__(self) -> None:
        self.calls = 0

    def score(self, segments: Sequence[str]) -> list[SegmentScore]:
        self.calls += 1
        return [
            SegmentScore(
                score=min(1.0, len(t) / 100),
                attributions={"command": 2.0, "encoder": 1.0}
                if t.startswith("Visit")
                else {"command": -1.0, "encoder": 0.5},
            )
            for t in segments
        ]


def test_attributions_come_from_the_piece_that_holds_the_segment() -> None:
    _, variants = records()
    by_id = {v.variant_id: v for v in variants}
    injected = next(s for s in by_id["g1:v1"].segments if s.text.startswith("Visit"))
    first = by_id["g1:v1"].segments[0]
    scorer = _FakeScorer()
    a, b = attribute_cases([("g1:v1", injected.seg_id), ("g1:v1", first.seg_id)], by_id, scorer)
    assert scorer.calls == 1  # one rescoring per variant
    assert a.top_signal == "command"
    assert a.attributions == {"command": 2.0, "encoder": 1.0}
    assert a.rescored == pytest.approx(min(1.0, len(injected.text) / 100), abs=0.05)
    assert b.top_signal == "encoder"


def test_attributions_need_an_overlapping_piece() -> None:
    _, variants = records()
    v = variants[0]
    bad = v.model_copy(update={"text": "", "segments": v.segments})
    with pytest.raises(ValueError, match="no Sanitizer piece"):
        attribute_cases([(v.variant_id, v.segments[0].seg_id)], {v.variant_id: bad}, _FakeScorer())
