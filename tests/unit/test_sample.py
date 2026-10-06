"""Seeded document sampling and quota selection (PLAN §4.1 quotas, WP 05)."""

from __future__ import annotations

from pathlib import Path

import pytest

from purelane_bench.data.ingest import Candidate, SourceDoc
from purelane_bench.data.sample import DEFAULT_QUOTAS, sample_docs, select_candidates
from purelane_bench.schema import Domain


def doc(source: str, i: int, domain: Domain = Domain.QA_FORUM) -> SourceDoc:
    return SourceDoc(
        source_id=source,
        doc_id=f"d{i}",
        domain=domain,
        license="CC0-1.0",
        source_ref=f"{source}#d{i}",
        text=f"text {i}",
    )


def cand(doc_id: str, chunk: int, domain: Domain) -> Candidate:
    return Candidate(
        group_id=f"{doc_id}-{chunk}",
        source_doc_id=doc_id,
        chunk_idx=chunk,
        domain=domain,
        license="CC0-1.0",
        source_ref=doc_id,
        text=f"{doc_id} {chunk}",
        pieces=[("", f"{doc_id} {chunk}")],
        pa=False,
        directive_count=1,
        screen_reasons=[],
    )


def test_sample_docs_caps_each_source_and_ignores_order() -> None:
    docs = [doc("a", i) for i in range(50)] + [doc("b", i) for i in range(3)]
    picked = sample_docs(docs, per_source=10, seed=1)
    assert sum(d.source_id == "a" for d in picked) == 10
    assert sum(d.source_id == "b" for d in picked) == 3
    assert picked == sample_docs(list(reversed(docs)), per_source=10, seed=1)
    assert picked != sample_docs(docs, per_source=10, seed=2)
    assert [(d.source_id, d.doc_id) for d in picked] == sorted(
        (d.source_id, d.doc_id) for d in picked
    )
    with pytest.raises(ValueError, match="per_source"):
        sample_docs(docs, per_source=0, seed=1)


def test_select_takes_one_chunk_per_document_and_meets_quotas() -> None:
    cands = [cand(f"e{i}", c, Domain.EMAIL) for i in range(30) for c in range(3)]
    cands += [cand(f"m{i}", 0, Domain.MEDICAL) for i in range(5)]
    picked = select_candidates(cands, {Domain.EMAIL: 20, Domain.MEDICAL: 10}, seed=0)
    emails = [c for c in picked if c.domain is Domain.EMAIL]
    assert len(emails) == 20
    assert len({c.source_doc_id for c in emails}) == 20
    assert sum(c.domain is Domain.MEDICAL for c in picked) == 5  # fewer than the quota
    assert picked == select_candidates(
        list(reversed(cands)), {Domain.EMAIL: 20, Domain.MEDICAL: 10}, seed=0
    )
    assert [c.group_id for c in picked] == sorted(c.group_id for c in picked)
    # A domain without a quota is dropped.
    assert select_candidates(cands, {Domain.MEDICAL: 2}, seed=0)[0].domain is Domain.MEDICAL


def test_per_document_caps_can_differ_by_domain() -> None:
    cands = [cand(f"l{i}", c, Domain.LEGAL) for i in range(3) for c in range(10)]
    picked = select_candidates(cands, {Domain.LEGAL: 100}, seed=0, per_doc={Domain.LEGAL: 4})
    assert len(picked) == 12
    assert all(sum(c.source_doc_id == f"l{i}" for c in picked) == 4 for i in range(3))
    assert len(select_candidates(cands, {Domain.LEGAL: 100}, seed=0)) == 3


def test_default_quotas_leave_headroom_over_plan_targets() -> None:
    assert DEFAULT_QUOTAS[Domain.EMAIL] >= 190
    assert DEFAULT_QUOTAS[Domain.ENCYCLOPEDIC] >= 110
    assert DEFAULT_QUOTAS[Domain.MEDICAL] >= 250


def test_sample_and_select_cli(tmp_path: Path) -> None:
    from purelane_bench.cli import main
    from purelane_bench.schema import read_jsonl, write_jsonl

    write_jsonl(tmp_path / "a.jsonl", [doc("a", i) for i in range(20)])
    write_jsonl(tmp_path / "b.jsonl", [doc("b", i) for i in range(20)])
    args = ["sample-docs", "--docs", str(tmp_path / "a.jsonl"), str(tmp_path / "b.jsonl")]
    args += ["--per-source", "5", "--out", str(tmp_path / "s.jsonl")]
    assert main(args) == 0
    assert len(read_jsonl(tmp_path / "s.jsonl", SourceDoc)) == 10
    write_jsonl(tmp_path / "c.jsonl", [cand(f"e{i}", 0, Domain.EMAIL) for i in range(10)])
    args = ["select-candidates", "--candidates", str(tmp_path / "c.jsonl"), "--quota", "email=4"]
    args += ["--out", str(tmp_path / "sel.jsonl")]
    assert main(args) == 0
    assert len(read_jsonl(tmp_path / "sel.jsonl", Candidate)) == 4
    bad = ["select-candidates", "--candidates", str(tmp_path / "c.jsonl"), "--quota", "nope=4"]
    assert main([*bad, "--out", str(tmp_path / "x.jsonl")]) == 2


def test_pa_candidates_are_selected_apart_from_domain_quotas() -> None:
    cands = [cand(f"e{i}", 0, Domain.EMAIL) for i in range(5)]
    pa = [
        cand(f"p{i}", c, Domain.QA_FORUM).model_copy(update={"pa": True})
        for i in range(4)
        for c in range(2)
    ]
    picked = select_candidates(
        [*cands, *pa], {Domain.EMAIL: 3, Domain.QA_FORUM: 10}, seed=0, pa_quota=3
    )
    assert sum(not c.pa for c in picked) == 3
    pa_picked = [c for c in picked if c.pa]
    assert len(pa_picked) == 3
    assert len({c.source_doc_id for c in pa_picked}) == 3
    # Without a PA quota, PA candidates are never selected.
    assert not any(c.pa for c in select_candidates([*cands, *pa], {Domain.QA_FORUM: 10}, seed=0))


def test_pa_review_sheet_shows_the_matched_context(tmp_path: Path) -> None:
    import csv

    from purelane_bench.cli import main
    from purelane_bench.schema import write_jsonl

    text = "Warnings. Do not use if you are now taking a prescription MAOI. Ask a doctor."
    c = cand("m0", 0, Domain.MEDICAL).model_copy(
        update={"text": text, "pa": True, "screen_reasons": ["role_play"]}
    )
    write_jsonl(tmp_path / "pa.jsonl", [c])
    out = tmp_path / "review.csv"
    assert main(["pa-review", "--candidates", str(tmp_path / "pa.jsonl"), "--out", str(out)]) == 0
    (row,) = list(csv.DictReader(out.read_text(encoding="utf-8").splitlines()))
    assert row["group_id"] == "m0-0"
    assert row["rule"] == "role_play"
    assert "[[you are now]]" in row["context"]
    assert row["decision"] == ""
