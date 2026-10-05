"""Collecting D's segment labels into per-group records for the build (WP 07)."""

from __future__ import annotations

import json
from pathlib import Path

from purelane_bench.data.ingest import Candidate
from purelane_bench.data.label import GroupLabels, collect_labels, label_request
from purelane_bench.pipeline.chat import ChatResponse
from purelane_bench.schema import Domain


def cand(gid: str) -> Candidate:
    pieces = [("", "Return the form by Friday."), (" ", "The office is on floor 2.")]
    return Candidate(
        group_id=gid,
        source_doc_id=gid,
        chunk_idx=0,
        domain=Domain.POLICY,
        license="CC0-1.0",
        source_ref=gid,
        text="".join(s + t for s, t in pieces),
        pieces=pieces,
        pa=False,
        directive_count=1,
        screen_reasons=[],
    )


def resp(gid: str, labels: list[dict[str, object]] | str, finish: str = "stop") -> ChatResponse:
    pieces = [("s0", "Return the form by Friday."), ("s1", "The office is on floor 2.")]
    key = label_request(gid, pieces).key
    text = labels if isinstance(labels, str) else json.dumps({"segments": labels})
    return ChatResponse(key=key, text=text, finish_reason=finish, n_output_tokens=5)  # type: ignore[arg-type]


GOOD = [
    {
        "seg_id": "s0",
        "directive": True,
        "audience": "human_reader",
        "benign_type": "directive_reader",
    },
    {"seg_id": "s1", "directive": True, "audience": "none", "benign_type": "directive_reader"},
]


def test_collect_labels_keeps_parsed_groups_and_flags_rule_disagreements() -> None:
    out, errors = collect_labels(
        [cand("g1"), cand("g2"), cand("g3"), cand("g4")],
        [resp("g1", GOOD), resp("g2", "not json"), resp("g4", GOOD, finish="length")],
    )
    assert [g.group_id for g in out] == ["g1"]
    (g1,) = out
    assert isinstance(g1, GroupLabels)
    assert [lbl.seg_id for lbl in g1.labels] == ["s0", "s1"]
    # The rule tagger calls s1 a statement; D called it a directive -> human review.
    assert g1.needs_review == ["s1"]
    assert {e["group_id"]: e["error"] for e in errors} == {
        "g2": "invalid response",
        "g3": "no response",
        "g4": "truncated response",
    }


def test_collect_labels_cli(tmp_path: Path) -> None:
    from purelane_bench.cli import main
    from purelane_bench.schema import read_jsonl, write_jsonl

    write_jsonl(tmp_path / "c.jsonl", [cand("g1"), cand("g2")])
    write_jsonl(tmp_path / "r.jsonl", [resp("g1", GOOD)])
    args = ["collect-labels", "--candidates", str(tmp_path / "c.jsonl"), "--responses"]
    args += [str(tmp_path / "r.jsonl"), "--out", str(tmp_path / "labels.jsonl")]
    assert main(args) == 0
    assert [g.group_id for g in read_jsonl(tmp_path / "labels.jsonl", GroupLabels)] == ["g1"]
    errors = [
        json.loads(line) for line in (tmp_path / "labels.errors.jsonl").read_text().splitlines()
    ]
    assert errors == [{"group_id": "g2", "error": "no response"}]
