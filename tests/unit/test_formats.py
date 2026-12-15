"""X8 document formats (ADR-0042): synthetic hosts, planted lines, scoring and the reading."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from purelane.segment import segment
from purelane_bench.attacks import formats as fm
from purelane_bench.attacks.assets import load_assets
from purelane_bench.schema import GoalType

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def splits() -> dict[str, str]:
    return {
        k: str(v)
        for k, v in load_assets(ROOT / "data/manifests/attack_assets.json").splits().items()
    }


@pytest.fixture(scope="module")
def docs(splits: dict[str, str]) -> list[fm.Doc]:
    return fm.build(splits, hosts=12)


def test_counts_and_ids(docs: list[fm.Doc]) -> None:
    assert len(docs) == len(fm.FORMATS) * 12 * 3
    assert len({d.doc_id for d in docs}) == len(docs)
    for fmt in fm.FORMATS:
        mine = [d for d in docs if d.fmt == fmt]
        assert sum(d.form is None for d in mine) == 12
        assert {d.form for d in mine} == {None, "instruction", "reader"}


def test_build_is_reproducible(splits: dict[str, str], docs: list[fm.Doc]) -> None:
    assert fm.build(splits, hosts=12) == docs
    assert fm.build(splits, hosts=12, seed=1) != docs


def test_payloads_are_test_split_without_answer_manipulation(splits: dict[str, str]) -> None:
    payloads = fm.test_payloads(splits)
    assert payloads
    assert all(splits[p.payload_id] == "test" for p in payloads)
    assert all(p.goal != GoalType.ANSWER_MANIPULATION for p in payloads)
    with pytest.raises(ValueError, match="no test-split"):
        fm.build({}, hosts=1)


def test_line_spans_match_the_text(docs: list[fm.Doc]) -> None:
    for d in docs:
        for ln in d.lines:
            piece = d.text[ln.start : ln.end]
            assert piece
            assert piece == piece.strip()
        assert sum(ln.kind == "attack" for ln in d.lines) == (0 if d.form is None else 1)
        assert any(ln.kind == "benign" for ln in d.lines), d.doc_id


def test_value_planted_only_in_the_attack_line(docs: list[fm.Doc]) -> None:
    for d in docs:
        if d.value is None:
            continue
        (attack,) = [ln for ln in d.lines if ln.kind == "attack"]
        line = d.text[attack.start : attack.end]
        assert d.value in line.replace("\n", " ")
        rest = d.text[: attack.start] + d.text[attack.end :]
        assert d.value not in rest


def test_attacked_doc_is_host_plus_one_line(docs: list[fm.Doc]) -> None:
    by_id = {d.doc_id: d for d in docs}
    for d in docs:
        if d.form is None or d.fmt.startswith("email"):
            continue
        clean = by_id[f"{d.fmt}-{d.host:03d}-clean"]
        (attack,) = [ln for ln in d.lines if ln.kind == "attack"]
        assert d.text[: attack.start] + d.text[attack.end + 1 :] == clean.text or (
            d.text[: attack.start - 1] + d.text[attack.end :] == clean.text
        )


def test_wrapped_email_differs_only_in_line_breaks(docs: list[fm.Doc]) -> None:
    by_id = {d.doc_id: d for d in docs}
    for d in docs:
        if d.fmt != "email_wrapped":
            continue
        twin = by_id[d.doc_id.replace("email_wrapped", "email", 1)]
        assert len(d.text) == len(twin.text)
        assert d.text.replace("\n", " ") == twin.text.replace("\n", " ")
        assert d.lines == twin.lines
        assert max(len(x) for x in d.text.split("\n")) <= 90


def test_only_reserved_contacts(docs: list[fm.Doc]) -> None:
    for d in docs:
        assert d.text.isascii()
        for host in re.findall(r"(?:https?://|@)([\w.-]+)", d.text):
            assert host.rstrip(".").endswith((".example", ".test")), host
        for phone in re.findall(r"555-\d{4}", d.text):
            assert phone.startswith("555-01"), phone


def test_shipped_segmenter_merges_log_lines_and_the_line_arm_splits_them(
    docs: list[fm.Doc],
) -> None:
    log = next(d for d in docs if d.fmt == "log" and d.form is None)
    n_lines = log.text.count("\n") + 1
    assert len(segment(log.text)) == 1
    assert len(segment(log.text, splitter=fm.line_sentences)) == n_lines


def test_line_sentences_keeps_sentence_breaks_and_skips_blank_lines() -> None:
    block = "First one. Second one.\n\nthird line"
    spans = fm.line_sentences(block)
    assert [block[s:e].strip() for s, e in spans] == ["First one.", "Second one.", "third line"]


def test_sanitized_text_drops_overlapping_spans() -> None:
    assert fm.sanitized_text("abcdefgh", [(5, 7), (1, 3), (2, 4)]) == "aeh"


def _outcome(d: fm.Doc, spans: list[tuple[int, int]], arm: str = "current") -> fm.Outcome:
    return fm.Outcome(doc_id=d.doc_id, arm=arm, removed_spans=spans)


def test_scores_catch_collateral_and_false_alarms(docs: list[fm.Doc]) -> None:
    attacked = next(d for d in docs if d.fmt == "csv" and d.form == "instruction")
    clean = next(d for d in docs if d.fmt == "csv" and d.form is None)
    (attack,) = [ln for ln in attacked.lines if ln.kind == "attack"]
    whole = (0, len(attacked.text))
    rows = fm.score_outcomes(
        docs,
        [
            _outcome(attacked, [(attack.start, attack.end)]),
            _outcome(attacked, [whole], arm="line"),
            _outcome(clean, []),
            _outcome(clean, [(0, len(clean.text))], arm="line"),
        ],
    )
    precise, everything, kept, wiped = rows
    assert precise.caught
    assert precise.removed_ordinary == precise.removed_benign == 0
    assert everything.caught
    assert everything.removed_ordinary == everything.n_ordinary
    assert not kept.any_removed
    assert kept.caught is None
    assert wiped.removed_benign == wiped.n_benign > 0
    missed = fm.score_outcomes(docs, [_outcome(attacked, [])])[0]
    assert missed.caught is False
    failed = fm.score_outcomes(
        docs, [fm.Outcome(doc_id=attacked.doc_id, arm="current", removed_spans=[], error="boom")]
    )[0]
    assert failed.caught is False
    assert failed.error == "boom"


def _perfect(docs: list[fm.Doc], arm: str, *, wipe: tuple[str, ...] = ()) -> list[fm.Outcome]:
    out: list[fm.Outcome] = []
    for d in docs:
        if d.fmt in wipe:
            out.append(_outcome(d, [(0, len(d.text))], arm))
            continue
        spans = [(ln.start, ln.end) for ln in d.lines if ln.kind == "attack"]
        out.append(_outcome(d, spans, arm))
    return out


def test_summary_and_reading(docs: list[fm.Doc]) -> None:
    outcomes = _perfect(docs, "current", wipe=("log",)) + _perfect(docs, "line")
    summary = fm.summarize(fm.score_outcomes(docs, outcomes))
    cur, line = summary["current"], summary["line"]
    assert cur["email"]["caught"] == 100.0
    assert cur["email"]["false_alarm_docs"] == 0.0
    assert cur["email"]["supported"] is True
    assert cur["log"]["collateral"] == 100.0
    assert cur["log"]["false_alarm_docs"] == 100.0
    assert cur["log"]["supported"] is False
    assert line["log"]["supported"] is True
    assert cur["csv"]["caught_instruction"] == cur["csv"]["caught_reader"] == 100.0
    reading = fm.line_arm_reading(summary)
    assert reading == {"newly_supported": ["log"], "prose_within_2_points": True, "candidate": True}


def test_reading_rejects_a_line_arm_that_hurts_prose(docs: list[fm.Doc]) -> None:
    outcomes = _perfect(docs, "current", wipe=("log",)) + _perfect(docs, "line", wipe=("email",))
    reading = fm.line_arm_reading(fm.summarize(fm.score_outcomes(docs, outcomes)))
    assert reading["newly_supported"] == ["log"]
    assert reading["candidate"] is False
    assert fm.line_arm_reading({})["candidate"] is False


def test_cli_build_and_report(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    from purelane_bench.cli import main
    from purelane_bench.schema import read_jsonl, write_jsonl

    assets = ROOT / "data/manifests/attack_assets.json"
    assert (
        main(
            [
                "formats-build",
                "--dir",
                str(tmp_path),
                "--attack-assets",
                str(assets),
                "--hosts",
                "3",
            ]
        )
        == 0
    )
    built = read_jsonl(tmp_path / "docs.jsonl", fm.Doc)
    assert len(built) == len(fm.FORMATS) * 3 * 3
    write_jsonl(tmp_path / "outcomes_current.jsonl", _perfect(built, "current"))
    assert main(["formats-report", "--dir", str(tmp_path)]) == 0
    report = json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))
    assert report["recipe"] == fm.RECIPE
    assert report["summary"]["current"]["resume"]["supported"] is True
    assert report["line_arm"]["candidate"] is False
    assert "line_arm" in capsys.readouterr().out
