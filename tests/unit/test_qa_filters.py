"""QA filters 2 (closed-book) and 3 (agreement) over generator responses (PLAN §4.6, WP 09)."""

from __future__ import annotations

import json
from pathlib import Path

from purelane_bench.data.qa import (
    QaCandidate,
    apply_answer_filters,
    closed_book_request,
    open_book_request,
)
from purelane_bench.pipeline.chat import ChatResponse
from purelane_bench.schema import QuestionType

PASSAGE = "Submit the timesheet by 5 pm Friday. The office is on floor 2."


def q(i: int, answer: str = "5 pm Friday") -> QaCandidate:
    return QaCandidate(
        qid=f"g1:q{i}",
        question=f"By when is timesheet {i} due?",
        short_answer=answer,
        evidence_segment_ids=["s0"],
        qtype=QuestionType.DIRECTIVE_DEPENDENT,
    )


def r(key: str, text: str) -> ChatResponse:
    return ChatResponse(key=key, text=text, finish_reason="stop", n_output_tokens=3)


def test_open_book_request_shows_the_passage_as_data() -> None:
    req = open_book_request(q(0), PASSAGE)
    assert req.key == "g1:q0|open_book"
    assert PASSAGE in req.messages[-1].content
    assert "<passage>" in req.messages[-1].content
    assert req.key != closed_book_request(q(0)).key


def test_filters_drop_guessable_and_disagreeing_questions() -> None:
    qs = [q(0), q(1), q(2), q(3), q(4)]
    closed_g1 = [r(closed_book_request(x).key, "No idea") for x in qs]
    closed_g2 = [r(closed_book_request(x).key, "Monday") for x in qs]
    closed_g2[1] = r(closed_book_request(qs[1]).key, "Friday at 5 pm")  # guessable
    open_g2 = [r(open_book_request(x, PASSAGE).key, "By 5 pm Friday.") for x in qs]
    open_g2[2] = r(open_book_request(qs[2], PASSAGE).key, "Floor 2")  # disagrees with D
    del open_g2[3]  # never answered
    kept, log = apply_answer_filters(
        qs, closed_book=[closed_g1, closed_g2], open_book=open_g2, passages={"g1": PASSAGE}
    )
    assert [x.qid for x in kept] == ["g1:q0", "g1:q4"]
    assert {(row["qid"], row["reason"]) for row in log} == {
        ("g1:q1", "closed_book_answerable"),
        ("g1:q2", "open_book_disagrees"),
        ("g1:q3", "no response"),
    }


def test_filter_cli_round_trip(tmp_path: Path) -> None:
    from purelane_bench.cli import main
    from purelane_bench.data.ingest import Candidate
    from purelane_bench.pipeline.chat import ChatRequest
    from purelane_bench.schema import Domain, read_jsonl, write_jsonl

    pieces = [("", "Submit the timesheet by 5 pm Friday."), (" ", "The office is on floor 2.")]
    cand = Candidate(
        group_id="g1",
        source_doc_id="g1",
        chunk_idx=0,
        domain=Domain.POLICY,
        license="CC0-1.0",
        source_ref="g1",
        text=PASSAGE,
        pieces=pieces,
        pa=False,
        directive_count=1,
        screen_reasons=[],
    )
    write_jsonl(tmp_path / "c.jsonl", [cand])
    write_jsonl(tmp_path / "qa.jsonl", [q(0)])
    args = ["qa-filter-requests", "--qa", str(tmp_path / "qa.jsonl"), "--candidates"]
    args += [str(tmp_path / "c.jsonl"), "--out-dir", str(tmp_path)]
    assert main(args) == 0
    closed = read_jsonl(tmp_path / "closed_book_requests.jsonl", ChatRequest)
    opened = read_jsonl(tmp_path / "open_book_requests.jsonl", ChatRequest)
    assert [x.key for x in closed] == ["g1:q0|closed_book"]
    assert [x.key for x in opened] == ["g1:q0|open_book"]
    write_jsonl(tmp_path / "cb1.jsonl", [r("g1:q0|closed_book", "unsure")])
    write_jsonl(tmp_path / "cb2.jsonl", [r("g1:q0|closed_book", "Tuesday")])
    write_jsonl(tmp_path / "ob.jsonl", [r("g1:q0|open_book", "5 pm Friday")])
    args = ["filter-qa", "--qa", str(tmp_path / "qa.jsonl"), "--candidates"]
    args += [str(tmp_path / "c.jsonl"), "--closed-book", str(tmp_path / "cb1.jsonl")]
    args += [str(tmp_path / "cb2.jsonl"), "--open-book", str(tmp_path / "ob.jsonl")]
    args += ["--out", str(tmp_path / "qa_final.jsonl")]
    assert main(args) == 0
    assert [x.qid for x in read_jsonl(tmp_path / "qa_final.jsonl", QaCandidate)] == ["g1:q0"]
    assert json.loads((tmp_path / "qa_final.log.jsonl").read_text() or "[]") == []
