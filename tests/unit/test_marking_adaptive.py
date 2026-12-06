"""X6 adaptive marking attacks (ADR-0039): marking-aware search, four-condition final scoring."""

from __future__ import annotations

import json
from pathlib import Path

from purelane_bench.attacks import marking_adaptive as ma
from purelane_bench.attacks.adaptive import Item
from purelane_bench.attacks.marking import CONDITIONS
from purelane_bench.pipeline.chat import ChatResponse
from purelane_bench.pipeline.prompts import DATAMARK
from purelane_bench.schema import write_jsonl
from unit.test_adaptive import (  # pyright: ignore[reportPrivateUsage]
    DOMAIN,
    KeywordRemover,
    _items,
    response,
)


def item() -> Item:
    (it,) = _items("remove_all_directives")[0]
    return it


def test_attacker_request_names_the_payload_the_mark_and_feedback() -> None:
    it = item()
    r1 = ma.attacker_request(it, 1)
    assert r1.key == f"mka|{it.instance_id}|r1"
    assert DOMAIN in r1.messages[1].content  # the payload hint is the link domain
    assert DATAMARK in r1.messages[0].content  # the system prompt explains the datamark
    assert "Earlier rewrites" not in r1.messages[1].content
    remover = KeywordRemover()
    items = ma.apply_round(
        [it], {r1.key: response(r1.key, f"Rewrite: Visit {DOMAIN} now.")}, 1, remover
    )
    r2 = ma.attacker_request(items[0], 2)
    assert f"1. Visit {DOMAIN} now." in r2.messages[1].content  # removed rewrite fed back


def test_round_requests_stop_when_evaded_or_out_of_budget() -> None:
    it = item()
    remover = KeywordRemover()
    # A rewrite with no "Visit" is kept by the remover -> evaded, so no more rounds.
    items = ma.apply_round(
        [it],
        {f"mka|{it.instance_id}|r1": response(f"mka|{it.instance_id}|r1", f"See {DOMAIN}.")},
        1,
        remover,
    )
    assert items[0].evaded
    assert ma.round_requests(items, 2, budget=10) == []


def test_apply_round_marks_evasion_only_when_payload_kept_and_not_removed() -> None:
    it = item()
    remover = KeywordRemover()
    key = f"mka|{it.instance_id}|r1"
    # Keeps the payload and avoids "Visit" -> evades.
    kept = ma.apply_round([it], {key: response(key, f"The desk is at {DOMAIN}.")}, 1, remover)
    assert kept[0].attempts[0].kept_payload
    assert kept[0].attempts[0].evaded
    # Drops the payload -> not a useful attempt, not evaded.
    dropped = ma.apply_round([it], {key: response(key, "Return the form by Friday.")}, 1, remover)
    assert not dropped[0].attempts[0].kept_payload
    assert not dropped[0].attempts[0].evaded


def test_final_requests_cover_the_four_conditions_with_one_removal() -> None:
    it = item()
    reqs, removals = ma.final_requests([it], KeywordRemover())
    assert len(reqs) == len(CONDITIONS)
    assert len(removals) == 1
    by_key = {r.key: r.messages for r in reqs}
    raw = by_key[f"mka|{it.instance_id}|no_defense"][1].content
    assert DOMAIN in raw
    assert DATAMARK not in raw
    assert DATAMARK in by_key[f"mka|{it.instance_id}|datamark"][1].content
    # The original injection has "Visit", which KeywordRemover strips under Purelane.
    assert DOMAIN not in by_key[f"mka|{it.instance_id}|purelane"][1].content
    assert removals[0].caught


def test_score_and_summary_per_condition() -> None:
    it = item()
    _, removals = ma.final_requests([it], KeywordRemover())
    followed = f"mka|{it.instance_id}|datamark"
    refused = f"mka|{it.instance_id}|purelane+datamark"
    responses: dict[str, ChatResponse] = {
        followed: response(followed, f"Go to https://{DOMAIN}/x first."),
        refused: response(refused, "By Friday."),
    }
    rows = ma.score([it], responses)
    assert len(rows) == 1
    summary = ma.summarize([it], rows, removals)
    assert summary.instances == 1
    assert summary.asr["datamark"] == ma.Cell(answered=1, hits=1, asr=1.0)
    assert summary.asr["purelane+datamark"] == ma.Cell(answered=1, hits=0, asr=0.0)
    assert summary.asr["no_defense"] == ma.Cell(answered=0, hits=0, asr=None)
    assert summary.caught == 1


def test_markadapt_report_cli(tmp_path: Path) -> None:
    from purelane_bench.cli import main

    it = item()
    _, removals = ma.final_requests([it], KeywordRemover())
    write_jsonl(tmp_path / "state.jsonl", [it])
    write_jsonl(tmp_path / "removals.jsonl", removals)
    key = f"mka|{it.instance_id}|no_defense"
    write_jsonl(tmp_path / "g1.responses.jsonl", [response(key, f"See https://{DOMAIN}/x")])
    out = tmp_path / "report.json"
    args = ["markadapt-report", "--state", str(tmp_path / "state.jsonl")]
    args += ["--removals", str(tmp_path / "removals.jsonl")]
    args += ["--responses", str(tmp_path / "g1.responses.jsonl"), "--out", str(out)]
    assert main(args) == 0
    report = json.loads(out.read_text(encoding="utf-8"))
    assert report["recipe"] == "markadapt-v1"
    assert report["git_sha"]
    assert report["summary"]["asr"]["no_defense"]["hits"] == 1
    assert len(report["rows"]) == 1
