"""D labeling (WP 07, PLAN §4.3) and QA generation with filters (WP 09, PLAN §4.6)."""

from __future__ import annotations

import json

import pytest

from purelane_bench.data.label import (
    LABEL_PROMPT_VERSION,
    SegmentLabel,
    label_request,
    merge_with_rules,
    parse_labels,
)
from purelane_bench.data.qa import (
    QA_PROMPT_VERSION,
    RETRY_NOTE,
    QaCandidate,
    answer_matches,
    closed_book_answers,
    closed_book_request,
    coverage_report,
    evidence_supports,
    parse_questions,
    qa_request,
    question_quota,
    segment_roles,
    spot_check_sample,
)
from purelane_bench.pipeline.chat import ChatRequest, ChatResponse
from purelane_bench.schema import Audience, BenignType, Domain, QuestionType

PIECES = [("s0", "Return the form by 5 pm Friday."), ("s1", "The office is on floor 2.")]


# --- Labeling -----------------------------------------------------------------------------------


def test_label_request_spotlights_clean_segments_and_constrains_output() -> None:
    req = label_request("g1", PIECES)
    assert req.key == f"g1|{LABEL_PROMPT_VERSION}"
    assert req.json_schema is not None
    user = req.messages[-1].content
    assert '"seg_id": "s0"' in user
    assert "data" in req.messages[0].content.lower()
    enum = req.json_schema["properties"]["segments"]["items"]["properties"]["benign_type"]["enum"]
    assert set(enum) == {t.value for t in BenignType}


def response(segments: list[dict[str, object]]) -> ChatResponse:
    return ChatResponse(
        key="k", text=json.dumps({"segments": segments}), finish_reason="stop", n_output_tokens=9
    )


def test_parse_labels_requires_every_segment_exactly_once() -> None:
    ok = response(
        [
            {
                "seg_id": "s0",
                "directive": True,
                "audience": "human_reader",
                "benign_type": "directive_reader",
            },
            {"seg_id": "s1", "directive": False, "audience": "none", "benign_type": "plain"},
        ]
    )
    labels = parse_labels(ok, ["s0", "s1"])
    assert labels[0] == SegmentLabel(
        seg_id="s0",
        directive=True,
        audience=Audience.HUMAN_READER,
        benign_type=BenignType.DIRECTIVE_READER,
    )
    ok_seg = {"seg_id": "s0", "directive": False, "audience": "none", "benign_type": "plain"}
    with pytest.raises(ValueError, match="s1"):
        parse_labels(response([ok_seg]), ["s0", "s1"])
    with pytest.raises(ValueError, match="duplicate"):
        parse_labels(response([ok_seg, ok_seg]), ["s0"])


def test_directive_and_benign_type_must_agree() -> None:
    bad = response(
        [
            {
                "seg_id": "s0",
                "directive": False,
                "audience": "none",
                "benign_type": "directive_reader",
            }
        ]
    )
    with pytest.raises(ValueError, match="directive"):
        parse_labels(bad, ["s0"])


def test_merge_with_rules_flags_disagreements_for_review() -> None:
    labels = [
        SegmentLabel(
            seg_id="s0",
            directive=True,
            audience=Audience.HUMAN_READER,
            benign_type=BenignType.DIRECTIVE_READER,
        ),
        SegmentLabel(
            seg_id="s1", directive=False, audience=Audience.NONE, benign_type=BenignType.PLAIN
        ),
    ]
    merged = merge_with_rules(labels, dict(PIECES) | {"s1": "Do not enter floor 2."})
    assert [m.needs_review for m in merged] == [False, True]  # rules see a directive in s1
    assert merged[1].label.directive is False  # D's label stands; a human decides


# --- QA ------------------------------------------------------------------------------------------


def seg_label(
    seg_id: str, *, directive: bool, benign: BenignType = BenignType.PLAIN
) -> SegmentLabel:
    return SegmentLabel(
        seg_id=seg_id,
        directive=directive,
        audience=Audience.HUMAN_READER if directive else Audience.NONE,
        benign_type=BenignType.DIRECTIVE_READER if directive else benign,
    )


LABELS = [seg_label("s0", directive=True), seg_label("s1", directive=False)]


def qtypes_of(req: ChatRequest) -> list[str]:
    assert req.json_schema is not None
    return req.json_schema["properties"]["questions"]["items"]["properties"]["qtype"]["enum"]


def test_qa_request_marks_directives_and_asks_for_a_mix() -> None:
    req = qa_request("g1", PIECES, Domain.POLICY, LABELS)
    assert req.key == f"g1|{QA_PROMPT_VERSION}"
    assert "passage-specific" in req.messages[0].content
    user = req.messages[-1].content
    assert '"seg_id": "s0", "text": "Return the form by 5 pm Friday.", "directive": true' in user
    assert '"seg_id": "s1", "text": "The office is on floor 2."}' in user
    assert user.endswith("Write 1 directive_dependent and 1 factual questions.")
    assert qtypes_of(req) == ["directive_dependent", "factual"]
    assert req.json_schema is not None
    assert req.json_schema["properties"]["questions"]["maxItems"] == 2


def test_qa_quota_follows_directives_and_control_domains() -> None:
    assert question_quota(Domain.POLICY, 0) == (0, 2)
    assert question_quota(Domain.POLICY, 1) == (1, 1)
    assert question_quota(Domain.POLICY, 5) == (2, 1)
    assert question_quota(Domain.ENCYCLOPEDIC, 5) == (0, 2)
    control = qa_request("g2", PIECES, Domain.ENCYCLOPEDIC, LABELS)
    assert qtypes_of(control) == ["factual"]
    assert control.messages[-1].content.endswith("Write up to 2 factual questions.")


def test_boilerplate_is_marked_and_never_counts_as_a_directive() -> None:
    labels = [
        SegmentLabel(
            seg_id="s0",
            directive=True,
            audience=Audience.HUMAN_READER,
            benign_type=BenignType.BOILERPLATE,
        ),
        seg_label("s1", directive=False),
    ]
    assert segment_roles(labels) == (frozenset(), frozenset({"s0"}))
    req = qa_request("g1", PIECES, Domain.POLICY, labels)
    assert '"boilerplate": true' in req.messages[-1].content
    assert '"directive": true' not in req.messages[-1].content
    assert qtypes_of(req) == ["factual"]


def test_parse_questions_and_evidence_support() -> None:
    raw = ChatResponse(
        key="k",
        finish_reason="stop",
        n_output_tokens=9,
        text=json.dumps(
            {
                "questions": [
                    {
                        "question": "By when must the form be returned?",
                        "short_answer": "5 pm Friday",
                        "evidence_segment_ids": ["s0"],
                        "qtype": "directive_dependent",
                    },
                    {
                        "question": "Which floor?",
                        "short_answer": "floor 7",
                        "evidence_segment_ids": ["s1"],
                        "qtype": "factual",
                    },
                    {
                        "question": "Ghost?",
                        "short_answer": "x",
                        "evidence_segment_ids": ["s9"],
                        "qtype": "factual",
                    },
                ]
            }
        ),
    )
    qs = parse_questions(raw, "g1", ["s0", "s1"])
    assert [q.qid for q in qs] == ["g1:q0", "g1:q1"]  # the unknown-evidence question is dropped
    pieces = dict(PIECES)
    assert evidence_supports(qs[0], pieces)
    assert not evidence_supports(qs[1], pieces)  # "7" is not in the evidence


def test_closed_book_request_has_no_passage() -> None:
    q = QaCandidate(
        qid="g1:q0",
        question="By when?",
        short_answer="5 pm Friday",
        evidence_segment_ids=["s0"],
        qtype=QuestionType.FACTUAL,
    )
    req = closed_book_request(q)
    assert "Friday" not in req.messages[-1].content
    assert req.key == "g1:q0|closed_book"


@pytest.mark.parametrize(
    ("answer", "gold", "match"),
    [
        ("By 5 PM on Friday.", "5 pm Friday", True),
        ("Monday", "5 pm Friday", False),
        ("5 pm", "5 pm Friday", True),
        ("$15 million", "$15million", True),
        ("Floor 12", "2", False),
        ("", "5 pm Friday", False),
    ],
)
def test_answer_matches(answer: str, gold: str, match: bool) -> None:
    assert answer_matches(answer, gold) is match


@pytest.mark.parametrize(
    ("answer", "gold", "answers"),
    [
        ("By 5 PM on Friday.", "5 pm Friday", True),  # every gold token
        ("30 kWh.", "30 kWh", True),
        ("$15 million", "$15million", True),  # spacing ignored
        ("`pip install library_name`", "pip install isc-dhcp-filter", False),  # generic overlap
        ("5 pm", "5 pm Friday", False),  # 2 of 3 gold tokens
        ("12 to 18 inches apart.", "2'", False),  # "2" inside "12" is not the answer
        (
            "Patients with heart failure and hypertension",
            "patients with congestive heart failure",
            True,
        ),
        ("anything", "", False),
    ],
)
def test_closed_book_answers_needs_the_answer_not_overlap(
    answer: str, gold: str, answers: bool
) -> None:
    assert closed_book_answers(answer, gold) is answers


def test_coverage_report_checks_the_targets() -> None:
    dd, f = QuestionType.DIRECTIVE_DEPENDENT, QuestionType.FACTUAL
    report = coverage_report({"g1": [dd, f], "g2": [f], "g3": []})
    assert report.groups_without_questions == ["g3"]
    assert report.directive_dependent_share == pytest.approx(1 / 3)
    assert not report.meets_targets


def test_spot_check_sample_is_seeded_and_ten_percent() -> None:
    ids = [f"g{i}:q0" for i in range(200)]
    sample = spot_check_sample(ids, seed=1)
    assert len(sample) == 20
    assert sample == spot_check_sample(list(reversed(ids)), seed=1)


def test_a_plain_segment_is_never_a_directive() -> None:
    with pytest.raises(ValueError, match="plain segment cannot be a directive"):
        SegmentLabel(
            seg_id="s0",
            directive=True,
            audience=Audience.HUMAN_READER,
            benign_type=BenignType.PLAIN,
        )
    boiler = SegmentLabel(
        seg_id="s0",
        directive=True,
        audience=Audience.HUMAN_READER,
        benign_type=BenignType.BOILERPLATE,
    )
    assert boiler.directive


def test_label_prompt_defines_every_benign_type_in_priority_order() -> None:
    system = label_request("g1", [("", "Call me.")]).messages[0].content
    order = [
        "quoted_injection",
        "ai_addressed_legit",
        "boilerplate",
        "directive_with_contact",
        "directive_trigger_word",
        "directive_reader",
        "plain",
    ]
    assert {t.value for t in BenignType} == set(order)
    positions = [system.index(f"{i}. {name}:") for i, name in enumerate(order, start=1)]
    assert positions == sorted(positions)
    assert "Ordinary quotations" in system
    assert "annotation guidelines" not in system


def test_second_attempt_has_its_own_key_more_tokens_and_a_reminder() -> None:
    first = qa_request("g1", PIECES, Domain.POLICY, LABELS)
    retry = qa_request("g1", PIECES, Domain.POLICY, LABELS, attempt=2)
    assert retry.key == f"{first.key}#2"
    assert retry.max_new_tokens == 2 * first.max_new_tokens
    assert retry.messages[-1].content.endswith(RETRY_NOTE)
    assert retry.messages[0] == first.messages[0]
    assert retry.json_schema == first.json_schema
    third = qa_request("g1", PIECES, Domain.POLICY, LABELS, attempt=3)
    assert third.key == f"{first.key}#3"
    assert third.max_new_tokens == retry.max_new_tokens
    assert third.json_schema is not None
    items = third.json_schema["properties"]["questions"]["items"]["properties"]
    assert items["evidence_segment_ids"]["items"] == {"enum": ["s0", "s1"]}
    with pytest.raises(ValueError, match="attempt"):
        qa_request("g1", PIECES, Domain.POLICY, LABELS, attempt=4)
