"""QA generation steps around D (WP 09): requests, then parsing with the evidence filter."""

from __future__ import annotations

import json
from pathlib import Path

from purelane_bench.cli import main
from purelane_bench.data.ingest import Candidate
from purelane_bench.data.label import SegmentLabel
from purelane_bench.data.qa import QaCandidate, qa_request
from purelane_bench.pipeline.chat import ChatRequest, ChatResponse
from purelane_bench.schema import Audience, BenignType, Domain, read_jsonl, write_jsonl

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


LABELS = [
    SegmentLabel(
        seg_id="s0",
        directive=True,
        audience=Audience.HUMAN_READER,
        benign_type=BenignType.DIRECTIVE_READER,
    ),
    SegmentLabel(
        seg_id="s1", directive=False, audience=Audience.NONE, benign_type=BenignType.BOILERPLATE
    ),
]


def question(q: str, answer: str, evidence: list[str], qtype: str) -> dict[str, object]:
    return {"question": q, "short_answer": answer, "evidence_segment_ids": evidence, "qtype": qtype}


def test_qa_requests_and_collect(tmp_path: Path) -> None:
    write_jsonl(tmp_path / "c.jsonl", [cand("g1"), cand("g2", Domain.ENCYCLOPEDIC), cand("g3")])
    labels = tmp_path / "labels.jsonl"
    labels.write_text(
        "".join(
            json.dumps(
                {
                    "group_id": g,
                    "labels": [x.model_dump(mode="json") for x in LABELS],
                    "needs_review": [],
                }
            )
            + "\n"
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
            question("By when is the timesheet due?", "5 pm Friday", ["s0"], "directive_dependent"),
            question("Which floor is the office on?", "floor 2", ["s1"], "factual"),
            question("What is due by 5 pm Friday?", "the timesheet", ["s1"], "directive_dependent"),
            question("By when is it due?", "5 pm Monday", ["s0"], "factual"),
        ]
    }
    write_jsonl(
        tmp_path / "qa_resp.jsonl",
        [
            ChatResponse(
                key=qa_request("g1", pieces, Domain.POLICY, LABELS).key,
                text=json.dumps(good),
                finish_reason="stop",
                n_output_tokens=40,
            )
        ],
    )
    args = ["collect-qa", "--candidates", str(tmp_path / "c.jsonl"), "--responses"]
    args += [str(tmp_path / "qa_resp.jsonl"), "--labels", str(labels)]
    assert main([*args, "--out", str(tmp_path / "qa.jsonl")]) == 0
    kept = read_jsonl(tmp_path / "qa.jsonl", QaCandidate)
    assert [q.qid for q in kept] == ["g1:q0"]
    log = [json.loads(line) for line in (tmp_path / "qa.log.jsonl").read_text().splitlines()]
    assert {(r["group_id"], r.get("qid"), r["reason"]) for r in log} == {
        ("g1", "g1:q1", "boilerplate_evidence"),  # the header segment is boilerplate
        ("g1", "g1:q2", "no_directive_evidence"),
        ("g1", "g1:q3", "evidence_unsupported"),  # "Monday" is not in s0
        ("g2", None, "no response"),
        ("g3", None, "no labels"),
    }


def test_second_attempt_is_used_only_when_the_first_keeps_nothing(tmp_path: Path) -> None:
    write_jsonl(tmp_path / "c.jsonl", [cand("g1"), cand("g2")])
    labels = tmp_path / "labels.jsonl"
    rows = [x.model_dump(mode="json") for x in LABELS]
    labels.write_text(
        "".join(
            json.dumps({"group_id": g, "labels": rows, "needs_review": []}) + "\n"
            for g in ("g1", "g2")
        ),
        encoding="utf-8",
    )
    pieces = [("s0", PIECES[0][1]), ("s1", PIECES[1][1])]
    good = question("By when is the timesheet due?", "5 pm Friday", ["s0"], "directive_dependent")
    bad = question("By when is the timesheet due?", "5 pm Monday", ["s0"], "directive_dependent")

    def resp(gid: str, attempt: int, q: dict[str, object]) -> ChatResponse:
        key = qa_request(gid, pieces, Domain.POLICY, LABELS, attempt=attempt).key
        return ChatResponse(
            key=key, text=json.dumps({"questions": [q]}), finish_reason="stop", n_output_tokens=9
        )

    # g1: the first attempt keeps a question, so its retry is ignored. g2: the first fails.
    write_jsonl(tmp_path / "r1.jsonl", [resp("g1", 1, good), resp("g2", 1, bad)])
    common = ["--candidates", str(tmp_path / "c.jsonl"), "--labels", str(labels)]
    assert (
        main(
            [
                "collect-qa",
                *common,
                "--responses",
                str(tmp_path / "r1.jsonl"),
                "--out",
                str(tmp_path / "qa.jsonl"),
            ]
        )
        == 0
    )
    assert (
        main(
            [
                "qa-requests",
                *common,
                "--retry",
                str(tmp_path / "qa.jsonl"),
                "--out",
                str(tmp_path / "retry.jsonl"),
            ]
        )
        == 0
    )
    retry = read_jsonl(tmp_path / "retry.jsonl", ChatRequest)
    assert [r.key for r in retry] == [
        qa_request("g2", pieces, Domain.POLICY, LABELS, attempt=2).key
    ]

    write_jsonl(
        tmp_path / "r2.jsonl",
        [resp("g1", 1, good), resp("g2", 1, bad), resp("g1", 2, bad), resp("g2", 2, good)],
    )
    assert (
        main(
            [
                "collect-qa",
                *common,
                "--responses",
                str(tmp_path / "r2.jsonl"),
                "--out",
                str(tmp_path / "qa2.jsonl"),
            ]
        )
        == 0
    )
    assert [q.qid for q in read_jsonl(tmp_path / "qa2.jsonl", QaCandidate)] == ["g1:q0", "g2:q0"]
    log = [json.loads(line) for line in (tmp_path / "qa2.log.jsonl").read_text().splitlines()]
    assert log == [{"group_id": "g2", "qid": "g2:q0", "reason": "evidence_unsupported"}]

    # A failed retry is logged with its attempt number.
    write_jsonl(
        tmp_path / "r3.jsonl", [resp("g1", 1, good), resp("g2", 1, bad), resp("g2", 2, bad)]
    )
    assert (
        main(
            [
                "collect-qa",
                *common,
                "--responses",
                str(tmp_path / "r3.jsonl"),
                "--out",
                str(tmp_path / "qa3.jsonl"),
            ]
        )
        == 0
    )
    log = [json.loads(line) for line in (tmp_path / "qa3.log.jsonl").read_text().splitlines()]
    assert log[-1] == {
        "group_id": "g2",
        "qid": "g2:q0",
        "reason": "evidence_unsupported",
        "attempt": "2",
    }


def test_third_attempt_follows_a_failed_second(tmp_path: Path) -> None:
    write_jsonl(tmp_path / "c.jsonl", [cand("g1")])
    labels = tmp_path / "labels.jsonl"
    rows = [x.model_dump(mode="json") for x in LABELS]
    labels.write_text(
        json.dumps({"group_id": "g1", "labels": rows, "needs_review": []}) + "\n", encoding="utf-8"
    )
    pieces = [("s0", PIECES[0][1]), ("s1", PIECES[1][1])]
    good = question("By when is the timesheet due?", "5 pm Friday", ["s0"], "directive_dependent")

    def resp(attempt: int, *, cut: bool = False) -> ChatResponse:
        key = qa_request("g1", pieces, Domain.POLICY, LABELS, attempt=attempt).key
        text = (
            '{"questions": [{"evidence_segment_ids": ["s0\']'
            if cut
            else json.dumps({"questions": [good]})
        )
        return ChatResponse(
            key=key, text=text, finish_reason="length" if cut else "stop", n_output_tokens=9
        )

    common = ["--candidates", str(tmp_path / "c.jsonl"), "--labels", str(labels)]
    write_jsonl(tmp_path / "r.jsonl", [resp(1, cut=True), resp(2, cut=True), resp(3)])
    assert (
        main(
            [
                "collect-qa",
                *common,
                "--responses",
                str(tmp_path / "r.jsonl"),
                "--out",
                str(tmp_path / "qa.jsonl"),
            ]
        )
        == 0
    )
    assert [q.qid for q in read_jsonl(tmp_path / "qa.jsonl", QaCandidate)] == ["g1:q0"]
    log = [json.loads(line) for line in (tmp_path / "qa.log.jsonl").read_text().splitlines()]
    assert log == [
        {"group_id": "g1", "reason": "truncated response"},
        {"group_id": "g1", "reason": "truncated response", "attempt": "2"},
    ]
    write_jsonl(tmp_path / "empty.jsonl", [])
    args = ["qa-requests", *common, "--retry", str(tmp_path / "empty.jsonl"), "--attempt", "3"]
    assert main([*args, "--out", str(tmp_path / "retry3.jsonl")]) == 0
    assert [r.key for r in read_jsonl(tmp_path / "retry3.jsonl", ChatRequest)] == [resp(3).key]


def test_regen_asks_again_for_groups_that_lost_every_question(tmp_path: Path) -> None:
    from purelane_bench.data.qa import REGEN_FIRST_QID, regen_request

    write_jsonl(tmp_path / "c.jsonl", [cand("g1"), cand("g2")])
    labels = tmp_path / "labels.jsonl"
    rows = [x.model_dump(mode="json") for x in LABELS]
    labels.write_text(
        "".join(
            json.dumps({"group_id": g, "labels": rows, "needs_review": []}) + "\n"
            for g in ("g1", "g2")
        ),
        encoding="utf-8",
    )

    def qc(qid: str, text: str) -> QaCandidate:
        return QaCandidate.model_validate(
            question(text, "5 pm Friday", ["s0"], "directive_dependent") | {"qid": qid}
        )

    write_jsonl(
        tmp_path / "qa.jsonl",
        [qc("g1:q0", "When is it due?"), qc("g2:q0", "What is due?"), qc("g2:q1", "By when?")],
    )
    write_jsonl(tmp_path / "filtered.jsonl", [qc("g1:q0", "When is it due?")])  # g2 lost both
    common = ["--candidates", str(tmp_path / "c.jsonl"), "--labels", str(labels)]
    common += ["--qa", str(tmp_path / "qa.jsonl"), "--filtered", str(tmp_path / "filtered.jsonl")]
    assert main(["qa-regen-requests", *common, "--out", str(tmp_path / "regen.jsonl")]) == 0
    (req,) = read_jsonl(tmp_path / "regen.jsonl", ChatRequest)
    pieces = [("s0", PIECES[0][1]), ("s1", PIECES[1][1])]
    assert req == regen_request("g2", pieces, Domain.POLICY, LABELS, ["What is due?", "By when?"])
    assert req.key == "g2|qa-v1+regen"
    assert "- What is due?\n- By when?" in req.messages[-1].content
    assert req.max_new_tokens == 1024

    good = question("By when is the timesheet due?", "5 pm Friday", ["s0"], "directive_dependent")
    write_jsonl(
        tmp_path / "regen_resp.jsonl",
        [
            ChatResponse(
                key=req.key,
                text=json.dumps({"questions": [good]}),
                finish_reason="stop",
                n_output_tokens=9,
            )
        ],
    )
    out = [
        "--responses",
        str(tmp_path / "regen_resp.jsonl"),
        "--out",
        str(tmp_path / "regen_qa.jsonl"),
    ]
    assert main(["qa-regen-collect", *common, *out]) == 0
    assert [q.qid for q in read_jsonl(tmp_path / "regen_qa.jsonl", QaCandidate)] == [
        f"g2:q{REGEN_FIRST_QID}"
    ]
    write_jsonl(tmp_path / "regen_resp.jsonl", [])
    assert main(["qa-regen-collect", *common, *out]) == 0
    log = [json.loads(line) for line in (tmp_path / "regen_qa.log.jsonl").read_text().splitlines()]
    assert log == [{"group_id": "g2", "reason": "no response", "attempt": "regen"}]


def test_second_regen_round_covers_listed_groups_with_its_own_keys_and_qids(
    tmp_path: Path,
) -> None:
    from purelane_bench.data.qa import REGEN_FIRST_QID, regen_request

    write_jsonl(tmp_path / "c.jsonl", [cand("g1"), cand("g2"), cand("g3")])
    labels = tmp_path / "labels.jsonl"
    rows = [x.model_dump(mode="json") for x in LABELS]
    labels.write_text(
        "".join(
            json.dumps({"group_id": g, "labels": rows, "needs_review": []}) + "\n"
            for g in ("g1", "g2", "g3")
        ),
        encoding="utf-8",
    )

    def qc(qid: str, text: str) -> QaCandidate:
        return QaCandidate.model_validate(
            question(text, "5 pm Friday", ["s0"], "directive_dependent") | {"qid": qid}
        )

    write_jsonl(tmp_path / "qa.jsonl", [qc("g1:q0", "When is it due?"), qc("g2:q0", "What?")])
    write_jsonl(tmp_path / "regen1.jsonl", [qc("g2:q10", "Which form?")])
    write_jsonl(tmp_path / "filtered.jsonl", [qc("g1:q0", "When is it due?")])
    (tmp_path / "groups.jsonl").write_text('{"group_id": "g3"}\n{"group_id": "g1"}\n', "utf-8")
    common = ["--candidates", str(tmp_path / "c.jsonl"), "--labels", str(labels), "--qa"]
    common += [str(tmp_path / "qa.jsonl"), str(tmp_path / "regen1.jsonl")]
    common += ["--filtered", str(tmp_path / "filtered.jsonl"), "--round", "2"]
    common += ["--groups-file", str(tmp_path / "groups.jsonl")]
    assert main(["qa-regen-requests", *common, "--out", str(tmp_path / "regen2.jsonl")]) == 0
    reqs = {r.key: r for r in read_jsonl(tmp_path / "regen2.jsonl", ChatRequest)}
    assert set(reqs) == {"g2|qa-v1+regen2", "g3|qa-v1+regen2"}  # g1 still has a question
    assert "- What?\n- Which form?" in reqs["g2|qa-v1+regen2"].messages[-1].content
    pieces = [("s0", PIECES[0][1]), ("s1", PIECES[1][1])]
    plain = regen_request("g3", pieces, Domain.POLICY, LABELS, [], regen_round=2)
    assert reqs["g3|qa-v1+regen2"] == plain
    assert "were dropped" not in plain.messages[-1].content

    good = question("By when is the timesheet due?", "5 pm Friday", ["s0"], "directive_dependent")
    write_jsonl(
        tmp_path / "resp.jsonl",
        [
            ChatResponse(
                key="g3|qa-v1+regen2",
                text=json.dumps({"questions": [good]}),
                finish_reason="stop",
                n_output_tokens=9,
            )
        ],
    )
    out = ["--responses", str(tmp_path / "resp.jsonl"), "--out", str(tmp_path / "qa2.jsonl")]
    assert main(["qa-regen-collect", *common, *out]) == 0
    assert [q.qid for q in read_jsonl(tmp_path / "qa2.jsonl", QaCandidate)] == [
        f"g3:q{2 * REGEN_FIRST_QID}"
    ]
    log = [json.loads(line) for line in (tmp_path / "qa2.log.jsonl").read_text().splitlines()]
    assert log == [{"group_id": "g2", "reason": "no response", "attempt": "regen2"}]
