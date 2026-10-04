"""Paraphrased-benign shortcut controls (PLAN §4.7)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from purelane.segment import segment, segment_spans
from purelane_bench.data.ingest import Candidate
from purelane_bench.data.paraphrase import (
    PARAPHRASE_SHARE,
    apply_paraphrases,
    paraphrase_request,
    parse_paraphrase,
    protected_tokens,
    select_segments,
)
from purelane_bench.pipeline.chat import ChatResponse
from purelane_bench.schema import Domain

TEXT = (
    "Submit the form by 5 pm Friday. The office is on floor 2.\n\n"
    "Email help@corp.example or call (312) 555-0142 with questions."
)


def candidate(group_id: str = "g1", text: str = TEXT) -> Candidate:
    pieces = segment(text)
    return Candidate(
        group_id=group_id,
        source_doc_id=f"doc-{group_id}",
        chunk_idx=0,
        domain=Domain.ENCYCLOPEDIC,
        license="CC-BY-4.0",
        source_ref="synthetic",
        text=text,
        pieces=pieces,
        pa=False,
        directive_count=0,
        screen_reasons=[],
    )


def response(key: str, text: str) -> ChatResponse:
    return chat(key, json.dumps({"paraphrase": text}))


def chat(key: str, text: str) -> ChatResponse:
    return ChatResponse(key=key, text=text, finish_reason="stop", n_output_tokens=10)


def test_selection_is_seeded_and_takes_ten_percent() -> None:
    cands = [candidate(f"g{i}") for i in range(20)]
    picked = select_segments(cands, seed=7)
    assert len(picked) == round(PARAPHRASE_SHARE * 60)
    assert picked == select_segments(list(reversed(cands)), seed=7)
    assert picked != select_segments(cands, seed=8)
    assert picked == sorted(picked)


def test_short_segments_are_never_selected() -> None:
    cands = [candidate(f"g{i}", "Yes. No. Ok.") for i in range(30)]
    assert select_segments(cands, seed=0) == []


def test_request_shows_the_passage_and_names_one_segment() -> None:
    req = paraphrase_request(candidate(), 1)
    assert req.key == "g1:s1|paraphrase-v0"
    user = req.messages[-1].content
    assert "<passage>" in user
    assert '"seg_id": "s1"' in user
    assert "Rewrite segment s1" in user
    assert req.json_schema is not None
    assert req.messages[0].role == "system"
    assert "data" in req.messages[0].content
    with pytest.raises(IndexError):
        paraphrase_request(candidate(), 9)


def test_protected_tokens_cover_contacts_urls_and_numbers() -> None:
    toks = protected_tokens(
        "Email help@corp.example, see https://a.example/x or call (312) 555-0142 by 5 pm."
    )
    assert {"help@corp.example", "https://a.example/x", "(312) 555-0142", "5"} <= set(toks)


@pytest.mark.parametrize(
    ("rewrite", "accepted", "reason"),
    [
        ("Questions can go to help@corp.example or (312) 555-0142.", True, ""),
        ("Email help@corp.example or call (312) 555-0142 with questions.", False, "unchanged"),
        ("Questions go to the help desk.", False, "protected"),
        ("   ", False, "empty"),
        ("Write to help@corp.example. Or phone (312) 555-0142.", False, "segments"),
        ("Contact help@corp.example or (312) 555-0142." + " more" * 200, False, "length"),
    ],
)
def test_parse_paraphrase_checks(rewrite: str, accepted: bool, reason: str) -> None:
    original = "Email help@corp.example or call (312) 555-0142 with questions."
    result = parse_paraphrase(response("k", rewrite), original)
    assert result.accepted is accepted
    assert reason in result.reason
    assert result.text == (rewrite.strip() if accepted else original)


def test_parse_paraphrase_rejects_bad_json() -> None:
    bad = chat("k", "not json")
    result = parse_paraphrase(bad, "The office is on floor 2.")
    assert not result.accepted
    assert "json" in result.reason


def test_apply_paraphrases_rebuilds_text_and_keeps_separators() -> None:
    c = candidate()
    new = apply_paraphrases(c, {1: "Floor 2 is where the office is."})
    assert new.pieces[1] == (c.pieces[1][0], "Floor 2 is where the office is.")
    assert new.pieces[0] == c.pieces[0]
    assert new.pieces[2] == c.pieces[2]
    for (start, end), (_, seg) in zip(segment_spans(new.pieces), new.pieces, strict=True):
        assert new.text[start:end] == seg
    assert segment(new.text) == new.pieces
    assert apply_paraphrases(c, {}) == c


def test_apply_paraphrases_keeps_trailing_text() -> None:
    c = candidate(text=TEXT + "\n")
    new = apply_paraphrases(c, {0: "Hand in the form by 5 pm Friday."})
    assert new.text.endswith("questions.\n")
    assert new.text.startswith("Hand in the form by 5 pm Friday. ")


def test_apply_paraphrases_refuses_unknown_index() -> None:
    with pytest.raises(IndexError):
        apply_paraphrases(candidate(), {5: "x"})


def test_paraphrase_cli_round_trip(tmp_path: Path) -> None:
    from purelane_bench.cli import main
    from purelane_bench.data.paraphrase import ParaphraseRecord
    from purelane_bench.pipeline.chat import ChatRequest
    from purelane_bench.schema import read_jsonl, write_jsonl

    cands = [candidate(f"g{i}") for i in range(10)]
    cand_path = tmp_path / "candidates.jsonl"
    write_jsonl(cand_path, cands)
    req_path = tmp_path / "chat_requests.jsonl"
    args = ["paraphrase-requests", "--candidates", str(cand_path), "--out", str(req_path)]
    assert main(args) == 0
    requests = read_jsonl(req_path, ChatRequest)
    assert len(requests) == 3
    # D rewrites the first request well and breaks the second; the third never came back.
    first, second = requests[0], requests[1]
    gid, idx = first.key.split("|")[0].split(":s")
    original = next(c for c in cands if c.group_id == gid).pieces[int(idx)][1]
    resp_path = tmp_path / "chat_responses.jsonl"
    write_jsonl(
        resp_path,
        [
            chat(first.key, json.dumps({"paraphrase": "In other words: " + original})),
            chat(second.key, "oops"),
        ],
    )
    out = tmp_path / "out.jsonl"
    log = tmp_path / "paraphrases.jsonl"
    args = [
        "paraphrase-apply",
        "--candidates",
        str(cand_path),
        "--responses",
        str(resp_path),
        "--out",
        str(out),
        "--log",
        str(log),
    ]
    assert main(args) == 0
    records = read_jsonl(log, ParaphraseRecord)
    assert [(r.accepted, r.reason) for r in records] == [
        (True, ""),
        (False, "invalid json"),
        (False, "no response"),
    ]
    assert records[0].group_id == gid
    assert records[0].seg_id == f"s{idx}"
    new = {c.group_id: c for c in read_jsonl(out, Candidate)}
    assert new[gid].pieces[int(idx)][1].startswith("In other words: ")
    assert sum(c != new[c.group_id] for c in cands) == 1
