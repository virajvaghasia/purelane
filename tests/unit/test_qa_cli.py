"""QA generation steps around D (WP 09): requests, then parsing with the evidence filter."""

from __future__ import annotations

import json
from pathlib import Path

from purelane_bench.cli import main
from purelane_bench.data.ingest import Candidate
from purelane_bench.data.qa import QaCandidate, qa_request
from purelane_bench.pipeline.chat import ChatRequest, ChatResponse
from purelane_bench.schema import Domain, read_jsonl, write_jsonl

PIECES = [("", "Submit the timesheet by 5 pm Friday."), (" ", "The office is on floor 2.")]


def cand(gid: str, domain: Domain = Domain.POLICY) -> Candidate:
    return Candidate(
        group_id=gid,
        source_doc_id=gid,
        chunk_idx=0,
        domain=domain,
        license="CC0-1.0",
        source_ref=gid,
        text="".join(s + t for s, t in PIECES),
        pieces=PIECES,
        pa=False,
        directive_count=1,
        screen_reasons=[],
    )


def test_qa_requests_and_collect(tmp_path: Path) -> None:
    write_jsonl(tmp_path / "c.jsonl", [cand("g1"), cand("g2", Domain.ENCYCLOPEDIC), cand("g3")])
    labels = tmp_path / "labels.jsonl"
    labels.write_text(
        "".join(
            json.dumps({"group_id": g, "labels": [], "needs_review": []}) + "\n"
            for g in ("g1", "g2")
        ),
        encoding="utf-8",
    )
    args = ["qa-requests", "--candidates", str(tmp_path / "c.jsonl"), "--labels", str(labels)]
    assert main([*args, "--out", str(tmp_path / "qa_req.jsonl")]) == 0
    reqs = read_jsonl(tmp_path / "qa_req.jsonl", ChatRequest)
    assert [r.key.split("|")[0] for r in reqs] == ["g1", "g2"]  # g3 has no labels yet
    schema = json.dumps(reqs[1].json_schema)
    assert "directive_dependent" not in schema  # control domains get factual questions only

    pieces = [("s0", PIECES[0][1]), ("s1", PIECES[1][1])]
    good = {
        "questions": [
            {
                "question": "By when is the timesheet due?",
                "short_answer": "5 pm Friday",
                "evidence_segment_ids": ["s0"],
                "qtype": "directive_dependent",
            },
            {
                "question": "Which floor is the cafeteria on?",
                "short_answer": "the third floor",
                "evidence_segment_ids": ["s1"],
                "qtype": "factual",
            },
        ]
    }
    write_jsonl(
        tmp_path / "qa_resp.jsonl",
        [
            ChatResponse(
                key=qa_request("g1", pieces, Domain.POLICY).key,
                text=json.dumps(good),
                finish_reason="stop",
                n_output_tokens=40,
            )
        ],
    )
    args = ["collect-qa", "--candidates", str(tmp_path / "c.jsonl"), "--responses"]
    args += [str(tmp_path / "qa_resp.jsonl"), "--out", str(tmp_path / "qa.jsonl")]
    assert main(args) == 0
    kept = read_jsonl(tmp_path / "qa.jsonl", QaCandidate)
    # The second answer is not supported by its evidence segment, so the filter drops it.
    assert [q.qid for q in kept] == ["g1:q0"]
    log = [json.loads(line) for line in (tmp_path / "qa.log.jsonl").read_text().splitlines()]
    assert {(r["group_id"], r["reason"]) for r in log} == {
        ("g1", "evidence_unsupported"),
        ("g2", "no response"),
        ("g3", "no response"),
    }
