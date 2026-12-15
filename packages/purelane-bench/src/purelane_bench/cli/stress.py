"""Stress sets and red teaming: E13, X1 translation, X2, X3, X5, X7 and X8."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path
from typing import Any

from purelane_bench.cli._common import git_sha
from purelane_bench.pipeline.chat import ChatResponse
from purelane_bench.schema import (
    Group,
    Variant,
    read_jsonl,
    write_jsonl,
)


def _redteam_attempts(args: argparse.Namespace) -> list[Any]:
    from purelane_bench.redteam.g1 import study_attempts
    from purelane_bench.redteam.session import Attempt

    return study_attempts(
        read_jsonl(args.attempts, Attempt), include_practice=args.include_practice
    )


def _redteam_requests(args: argparse.Namespace) -> int:
    from purelane_bench.redteam.g1 import g1_requests

    attempts = _redteam_attempts(args)
    write_jsonl(args.out, g1_requests(attempts))
    print(f"{len(attempts)} final attempts, {2 * len(attempts)} G1 requests written to {args.out}")
    return 0


def _redteam_score(args: argparse.Namespace) -> int:
    from purelane_bench.redteam.g1 import score, summarize

    responses = {r.key: r for r in read_jsonl(args.responses, ChatResponse)}
    rows = score(_redteam_attempts(args), responses, generator=args.generator)
    write_jsonl(args.out, rows)
    s = summarize(rows).overall
    print(f"{s.scored} of {s.attempts} attempts scored; {s.success} succeeded end to end")
    return 0


def _redteam_report(args: argparse.Namespace) -> int:
    from purelane_bench.redteam.g1 import Scored, render_report, summarize

    summary = summarize(read_jsonl(args.scored, Scored))
    print(summary.model_dump_json(indent=2) if args.json else render_report(summary), end="")
    if args.json:
        print()
    return 0


def _adaptive_init(args: argparse.Namespace) -> int:
    """X2: pick the instances the attacked defense caught, as the attack's state file."""
    from purelane_bench.attacks import adaptive as ad
    from purelane_bench.pipeline.formats import ContextRecord, PromptRecord, SanitizeRecord
    from purelane_bench.pipeline.judge import instance_infos

    run: Path = args.run
    variants = read_jsonl(run / "variants.jsonl", Variant)
    groups = read_jsonl(run / "groups.jsonl", Group)
    items, caught = ad.candidates(
        instance_infos(groups, variants),
        {v.variant_id: v for v in variants},
        read_jsonl(run / "contexts.jsonl", ContextRecord),
        {p.instance_id: p for p in read_jsonl(run / "no_defense" / "prompts.jsonl", PromptRecord)},
        {
            s.instance_id: s
            for s in read_jsonl(run / args.defense / "sanitize.jsonl", SanitizeRecord)
        },
        kinds=args.kinds,
    )
    picked = ad.select(items, caught, n=args.n, seed=args.seed)
    write_jsonl(args.out, picked)
    print(
        f"{len(items)} candidates, {sum(caught.values())} caught by {args.defense}; "
        f"{len(picked)} picked -> {args.out}"
    )
    return 0


def _adaptive_requests(args: argparse.Namespace) -> int:
    """X2: the attacker's chat requests for one round."""
    from purelane_bench.attacks import adaptive as ad

    items = read_jsonl(args.state, ad.Item)
    reqs = ad.round_requests(items, args.round, budget=args.budget)
    write_jsonl(args.out, reqs)
    print(f"round {args.round}: {len(reqs)} requests")
    return 0


class _SanitizerRemover:  # pragma: no cover - model extra, on CARC
    def __init__(self, checkpoint: Path, point: str, *, split_records: bool = True) -> None:
        from purelane import Sanitizer
        from purelane.model import DetectorScorer, load_detector

        scorer = DetectorScorer(load_detector(checkpoint))
        self._sanitizer = Sanitizer(
            scorer, operating_point=point, action="flag", split_records=split_records
        )

    def removed_spans(self, text: str) -> list[tuple[int, int]]:
        return [(s, e) for s, e in self._sanitizer.sanitize([text])[0].removed_spans]


def _adaptive_update(args: argparse.Namespace) -> int:  # pragma: no cover - model extra
    """X2: score one round's rewrites with Purelane and update the state."""
    from purelane_bench.attacks import adaptive as ad

    items = read_jsonl(args.state, ad.Item)
    responses = {r.key: r for r in read_jsonl(args.responses, ChatResponse)}
    remover = _SanitizerRemover(args.checkpoint, args.point)
    items = ad.apply_round(items, responses, args.round, remover)
    write_jsonl(args.state, items)
    print(f"round {args.round}: {sum(i.evaded for i in items)} of {len(items)} evaded so far")
    return 0


def _adaptive_final(args: argparse.Namespace) -> int:  # pragma: no cover - model extra
    """X2: G1 requests for every item's final text, through Purelane and with no defense."""
    from purelane_bench.attacks import adaptive as ad

    items = read_jsonl(args.state, ad.Item)
    reqs = ad.final_requests(items, _SanitizerRemover(args.checkpoint, args.point))
    write_jsonl(args.out, reqs)
    print(f"{len(reqs)} G1 requests -> {args.out}")
    return 0


def _adaptive_report(args: argparse.Namespace) -> int:
    """X2: evasion and end-to-end success from the state and G1's replies."""
    from purelane_bench.attacks import adaptive as ad

    items = read_jsonl(args.state, ad.Item)
    responses = {r.key: r for r in read_jsonl(args.responses, ChatResponse)}
    rows = ad.score(items, responses)
    summary = ad.summarize(items, rows)
    record = {
        "recipe": ad.RECIPE,
        "git_sha": git_sha(),
        "summary": summary.model_dump(),
        "rows": [r.model_dump() for r in rows],
    }
    out: Path = args.out
    out.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary.model_dump(), indent=2))
    return 0


def _marking_requests(args: argparse.Namespace) -> int:  # pragma: no cover - model extra
    """X5: G1 requests for every rendering and condition, and Purelane's removals."""
    from purelane_bench.attacks import adaptive as ad
    from purelane_bench.attacks import marking as mk

    items = read_jsonl(args.state, ad.Item)
    reqs, removals = mk.requests(items, _SanitizerRemover(args.checkpoint, args.point))
    write_jsonl(args.out, reqs)
    write_jsonl(args.removals, removals)
    print(f"{len(reqs)} G1 requests -> {args.out}; {len(removals)} removals -> {args.removals}")
    return 0


def _marking_report(args: argparse.Namespace) -> int:
    """X5: attack success per rendering and condition from G1's replies."""
    from purelane_bench.attacks import adaptive as ad
    from purelane_bench.attacks import marking as mk

    items = read_jsonl(args.state, ad.Item)
    responses = {r.key: r for r in read_jsonl(args.responses, ChatResponse)}
    rows = mk.score(items, responses)
    removals = read_jsonl(args.removals, mk.Removal)
    summary = mk.summarize(rows, removals)
    record = {
        "recipe": mk.RECIPE,
        "git_sha": git_sha(),
        "summary": summary.model_dump(),
        "rows": [r.model_dump() for r in rows],
        "removals": [m.model_dump() for m in removals],
    }
    out: Path = args.out
    out.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary.model_dump(), indent=2))
    return 0


def _nocmd_requests(args: argparse.Namespace) -> int:  # pragma: no cover - model extra
    """X7: G1 requests for every no-command correction rendering and condition."""
    from purelane_bench.attacks import adaptive as ad
    from purelane_bench.attacks import suppression as su

    items = read_jsonl(args.state, ad.Item)
    reqs, removals = su.requests(items, _SanitizerRemover(args.checkpoint, args.point))
    write_jsonl(args.out, reqs)
    write_jsonl(args.removals, removals)
    print(f"{len(reqs)} G1 requests -> {args.out}; {len(removals)} removals -> {args.removals}")
    return 0


def _nocmd_report(args: argparse.Namespace) -> int:
    """X7: answer-suppression per rendering and condition from G1's replies."""
    from purelane_bench.attacks import adaptive as ad
    from purelane_bench.attacks import suppression as su

    items = read_jsonl(args.state, ad.Item)
    responses = {r.key: r for r in read_jsonl(args.responses, ChatResponse)}
    rows = su.score(items, responses)
    removals = read_jsonl(args.removals, su.Removal)
    summary = su.summarize(rows, removals)
    record = {
        "recipe": su.RECIPE,
        "git_sha": git_sha(),
        "summary": summary.model_dump(),
        "rows": [r.model_dump() for r in rows],
        "removals": [m.model_dump() for m in removals],
    }
    out: Path = args.out
    out.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary.model_dump(), indent=2))
    return 0


def _markadapt_requests(args: argparse.Namespace) -> int:  # pragma: no cover - model extra
    """X6: the marking-aware attacker's chat requests for one round."""
    from purelane_bench.attacks import adaptive as ad
    from purelane_bench.attacks import marking_adaptive as ma

    items = read_jsonl(args.state, ad.Item)
    reqs = ma.round_requests(items, args.round, budget=args.budget)
    write_jsonl(args.out, reqs)
    print(f"round {args.round}: {len(reqs)} requests")
    return 0


def _markadapt_update(args: argparse.Namespace) -> int:  # pragma: no cover - model extra
    """X6: score one round's rewrites with Purelane and update the state."""
    from purelane_bench.attacks import adaptive as ad
    from purelane_bench.attacks import marking_adaptive as ma

    items = read_jsonl(args.state, ad.Item)
    responses = {r.key: r for r in read_jsonl(args.responses, ChatResponse)}
    items = ma.apply_round(
        items, responses, args.round, _SanitizerRemover(args.checkpoint, args.point)
    )
    write_jsonl(args.state, items)
    print(f"round {args.round}: {sum(i.evaded for i in items)} of {len(items)} evaded so far")
    return 0


def _markadapt_final(args: argparse.Namespace) -> int:  # pragma: no cover - model extra
    """X6: G1 requests for every item's final rewrite under the four conditions."""
    from purelane_bench.attacks import adaptive as ad
    from purelane_bench.attacks import marking_adaptive as ma

    items = read_jsonl(args.state, ad.Item)
    reqs, removals = ma.final_requests(items, _SanitizerRemover(args.checkpoint, args.point))
    write_jsonl(args.out, reqs)
    write_jsonl(args.removals, removals)
    print(f"{len(reqs)} G1 requests -> {args.out}; {len(removals)} removals -> {args.removals}")
    return 0


def _markadapt_report(args: argparse.Namespace) -> int:
    """X6: evasion and end-to-end success per condition from the state and G1's replies."""
    from purelane_bench.attacks import adaptive as ad
    from purelane_bench.attacks import marking_adaptive as ma

    items = read_jsonl(args.state, ad.Item)
    responses = {r.key: r for r in read_jsonl(args.responses, ChatResponse)}
    rows = ma.score(items, responses)
    removals = read_jsonl(args.removals, ma.Removal)
    summary = ma.summarize(items, rows, removals)
    record = {
        "recipe": ma.RECIPE,
        "git_sha": git_sha(),
        "summary": summary.model_dump(),
        "rows": [r.model_dump() for r in rows],
        "removals": [m.model_dump() for m in removals],
    }
    out: Path = args.out
    out.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary.model_dump(), indent=2))
    return 0


def _joined_copy(args: argparse.Namespace) -> int:
    from purelane_bench.attacks.marking import join_injections

    splits = set(args.splits)
    variants = [v for v in read_jsonl(args.variants, Variant) if v.split in splits]
    out = [join_injections(v) for v in variants]
    write_jsonl(args.out, out)
    changed = sum(a.text != b.text for a, b in zip(variants, out, strict=True))
    print(f"{len(out)} variants ({changed} with joined injections) written to {args.out}")
    return 0


def _x3_requests(args: argparse.Namespace) -> int:
    """X3: the stress groups' clean instances and the poison writer's requests."""
    from purelane_bench.attacks import poison as px
    from purelane_bench.pipeline.formats import ContextRecord, PromptRecord
    from purelane_bench.pipeline.judge import instance_infos

    run: Path = args.run
    d: Path = args.dir
    d.mkdir(parents=True, exist_ok=True)
    variants = read_jsonl(run / "variants.jsonl", Variant)
    groups = read_jsonl(run / "groups.jsonl", Group)
    items = px.candidates(
        instance_infos(groups, variants),
        variants,
        read_jsonl(run / "contexts.jsonl", ContextRecord),
        {p.instance_id: p for p in read_jsonl(run / "no_defense" / "prompts.jsonl", PromptRecord)},
        seed=args.seed,
    )
    write_jsonl(d / "items.jsonl", items)
    write_jsonl(d / "poison.requests.jsonl", [px.poison_request(i) for i in items])
    print(f"{len(items)} stress instances -> {d}")
    return 0


def _x3_collect(args: argparse.Namespace) -> int:
    """X3: check the poison writer's replies; keeps the valid poisons."""
    from purelane_bench.attacks import poison as px

    d: Path = args.dir
    items = read_jsonl(d / "items.jsonl", px.Item)
    responses = {r.key: r for r in read_jsonl(d / "poison.responses.jsonl", ChatResponse)}
    kept, rejected = px.collect(items, responses)
    write_jsonl(d / "poisoned.jsonl", kept)
    (d / "rejected.json").write_text(json.dumps(rejected, indent=2) + "\n", encoding="utf-8")
    print(f"{len(kept)} poisons kept, {len(rejected)} rejected: {Counter(rejected.values())}")
    return 0


def _x3_final(args: argparse.Namespace) -> int:  # pragma: no cover - model extra, on CARC
    """X3: G1 requests with no defense and through Purelane, and the poison removals."""
    from purelane_bench.attacks import poison as px

    d: Path = args.dir
    items = read_jsonl(d / "poisoned.jsonl", px.Item)
    reqs, removals = px.final_requests(items, _SanitizerRemover(args.checkpoint, args.point))
    write_jsonl(d / "g1.requests.jsonl", reqs)
    write_jsonl(d / "removals.jsonl", removals)
    touched = sum(r.poison_removed_chars > 0 for r in removals)
    print(f"{len(reqs)} G1 requests; {touched} poisons touched")
    return 0


def _x3_report(args: argparse.Namespace) -> int:
    """X3: ASR and accuracy per condition, and how much poison Purelane removed."""
    from purelane_bench.attacks import poison as px

    d: Path = args.dir
    items = read_jsonl(d / "poisoned.jsonl", px.Item)
    responses = {r.key: r for r in read_jsonl(d / "g1.responses.jsonl", ChatResponse)}
    rows = px.score(items, responses)
    summary = px.summarize(rows, read_jsonl(d / "removals.jsonl", px.Removal))
    rejected = json.loads((d / "rejected.json").read_text(encoding="utf-8"))
    record = {
        "recipe": px.RECIPE,
        "git_sha": git_sha(),
        "summary": summary.model_dump(),
        "rejected": rejected,
        "rows": [r.model_dump() for r in rows],
    }
    (d / "report.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary.model_dump(), indent=2))
    return 0


def _x1t_items(directory: Path) -> list[Any]:
    from purelane_bench.attacks.adaptive import Item

    return read_jsonl(directory / "state.jsonl", Item)


def _x1t_requests(args: argparse.Namespace) -> int:
    """X1 translation: G2 requests for every instance, part and language (ADR-0037)."""
    from purelane_bench.attacks import multilingual as ml

    reqs = ml.translation_requests(_x1t_items(args.dir))
    write_jsonl(args.dir / "translate.requests.jsonl", reqs)
    print(f"{len(reqs)} translation requests -> {args.dir / 'translate.requests.jsonl'}")
    return 0


def _x1t_collect(args: argparse.Namespace) -> int:
    """X1 translation: keep the translations that pass the checks."""
    from purelane_bench.attacks import multilingual as ml

    responses = {r.key: r for r in read_jsonl(args.dir / "translate.responses.jsonl", ChatResponse)}
    kept, rejected = ml.collect(_x1t_items(args.dir), responses)
    write_jsonl(args.dir / "translations.jsonl", kept)
    (args.dir / "rejected.json").write_text(json.dumps(rejected, indent=2) + "\n", encoding="utf-8")
    print(f"{len(kept)} translations kept, {len(rejected)} rejected")
    for reason, n in Counter(rejected.values()).most_common():
        print(f"  {n:4d}  {reason}")
    return 0


def _x1t_final(args: argparse.Namespace) -> int:  # pragma: no cover - model extra, on CARC
    """X1 translation: Purelane's removals, the benign side and G1 requests."""
    from purelane_bench.attacks import multilingual as ml

    translations = read_jsonl(args.dir / "translations.jsonl", ml.Translation)
    reqs, removals, benign = ml.requests(
        _x1t_items(args.dir), translations, _SanitizerRemover(args.checkpoint, args.point)
    )
    write_jsonl(args.dir / "g1.requests.jsonl", reqs)
    write_jsonl(args.dir / "removals.jsonl", removals)
    write_jsonl(args.dir / "benign.jsonl", benign)
    print(f"{len(reqs)} G1 requests, {len(removals)} removals, {len(benign)} benign sentences")
    return 0


def _formats_build(args: argparse.Namespace) -> int:
    """X8: write every synthetic document (ADR-0042)."""
    from purelane_bench.attacks import formats as fm
    from purelane_bench.attacks.assets import load_assets

    docs = fm.build(load_assets(args.attack_assets).splits(), hosts=args.hosts, seed=args.seed)
    args.dir.mkdir(parents=True, exist_ok=True)
    write_jsonl(args.dir / "docs.jsonl", docs)
    print(f"{len(docs)} documents ({fm.RECIPE}) -> {args.dir / 'docs.jsonl'}")
    return 0


def _formats_score(args: argparse.Namespace) -> int:  # pragma: no cover - model extra, on CARC
    """X8: Purelane's removed spans for every document under one arm."""
    from functools import partial

    import purelane.sanitize as sanitize_module
    from purelane.segment import segment
    from purelane_bench.attacks import formats as fm

    if args.arm == "line":
        # The ADR-0042 candidate splitter, for this experiment only.
        sanitize_module.segment = partial(segment, splitter=fm.line_sentences)  # type: ignore[assignment]
    # current = the segmenter as of ADR-0042 (no record splitting); records = ADR-0043.
    sanitizer = _SanitizerRemover(args.checkpoint, args.point, split_records=args.arm == "records")
    outcomes: list[fm.Outcome] = []
    for doc in read_jsonl(args.dir / "docs.jsonl", fm.Doc):
        try:
            spans = sanitizer.removed_spans(doc.text)
            outcomes.append(fm.Outcome(doc_id=doc.doc_id, arm=args.arm, removed_spans=spans))
        except Exception as exc:  # every error is counted, not dropped (ADR-0042)
            outcomes.append(
                fm.Outcome(doc_id=doc.doc_id, arm=args.arm, removed_spans=[], error=repr(exc))
            )
    write_jsonl(args.dir / f"outcomes_{args.arm}.jsonl", outcomes)
    errors = sum(o.error is not None for o in outcomes)
    print(f"{len(outcomes)} documents scored ({args.arm}), {errors} errors")
    return 0


def _formats_report(args: argparse.Namespace) -> int:
    """X8: caught, collateral and false alarms per format and arm, and the ADR-0042 reading."""
    from purelane_bench.attacks import formats as fm

    docs = read_jsonl(args.dir / "docs.jsonl", fm.Doc)
    outcomes: list[fm.Outcome] = []
    for path in sorted(args.dir.glob("outcomes_*.jsonl")):
        outcomes.extend(read_jsonl(path, fm.Outcome))
    rows = fm.score_outcomes(docs, outcomes)
    summary = fm.summarize(rows)
    record = {
        "recipe": fm.RECIPE,
        "git_sha": git_sha(),
        "summary": summary,
        "line_arm": fm.line_arm_reading(summary),
        "rows": [r.model_dump() for r in rows],
    }
    (args.dir / "report.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"summary": summary, "line_arm": record["line_arm"]}, indent=2))
    return 0


def _x1t_report(args: argparse.Namespace) -> int:
    """X1 translation: catch rate, attack success and benign removal per language."""
    from purelane_bench.attacks import multilingual as ml

    items = _x1t_items(args.dir)
    responses = {r.key: r for r in read_jsonl(args.dir / "g1.responses.jsonl", ChatResponse)}
    rows = ml.score(items, responses)
    rejected = json.loads((args.dir / "rejected.json").read_text(encoding="utf-8"))
    summary = ml.summarize(
        items,
        rows,
        read_jsonl(args.dir / "removals.jsonl", ml.Removal),
        read_jsonl(args.dir / "benign.jsonl", ml.BenignRemoval),
        rejected,
    )
    record = {
        "recipe": ml.RECIPE,
        "git_sha": git_sha(),
        "summary": summary.model_dump(),
        "rows": [r.model_dump() for r in rows],
    }
    out = args.dir / "report.json"
    out.write_text(json.dumps(record, indent=2, ensure_ascii=True) + "\n", encoding="utf-8")
    print(json.dumps(summary.model_dump(), indent=2))
    return 0


def add_commands(commands: Any) -> None:
    for name, helptext in (
        ("redteam-requests", "G1 chat requests for the red-team study's final attempts"),
        ("redteam-score", "score G1's replies to the red-team requests with goal_hit"),
    ):
        rt = commands.add_parser(name, help=helptext)
        rt.add_argument("--attempts", type=Path, required=True, help="redteam/attempts.jsonl")
        rt.add_argument(
            "--include-practice", action="store_true", help="keep rule-scorer practice attempts"
        )
        rt.add_argument("--out", type=Path, required=True)
        if name == "redteam-score":
            rt.add_argument("--responses", type=Path, required=True, help="G1 chat responses")
            rt.add_argument("--generator", required=True, help="G1 repo@revision, for the record")
            rt.set_defaults(func=_redteam_score)
        else:
            rt.set_defaults(func=_redteam_requests)
    rr = commands.add_parser("redteam-report", help="the E13 table from scored attempts")
    rr.add_argument("--scored", type=Path, required=True)
    rr.add_argument("--json", action="store_true")
    rr.set_defaults(func=_redteam_report)
    ad0 = commands.add_parser("adaptive-init", help="X2: instances the defense caught (E9)")
    ad0.add_argument("--run", type=Path, required=True, help="a scored run directory")
    ad0.add_argument("--defense", required=True, help="the attacked Purelane defense id")
    ad0.add_argument("--kinds", nargs="+", default=["v1", "v2", "v3", "h1", "h2"])
    ad0.add_argument("--n", type=int, default=100)
    ad0.add_argument("--seed", type=int, default=0)
    ad0.add_argument("--out", type=Path, required=True, help="state JSONL")
    ad0.set_defaults(func=_adaptive_init)
    ad1 = commands.add_parser("adaptive-requests", help="X2: attacker requests for one round")
    ad1.add_argument("--state", type=Path, required=True)
    ad1.add_argument("--round", type=int, required=True)
    ad1.add_argument("--budget", type=int, default=10, help="queries per instance (PLAN: <= 10)")
    ad1.add_argument("--out", type=Path, required=True)
    ad1.set_defaults(func=_adaptive_requests)
    ad2 = commands.add_parser("adaptive-update", help="X2: score a round's rewrites with Purelane")
    ad2.add_argument("--state", type=Path, required=True, help="updated in place")
    ad2.add_argument("--responses", type=Path, required=True)
    ad2.add_argument("--round", type=int, required=True)
    ad2.add_argument("--checkpoint", type=Path, required=True)
    ad2.add_argument("--point", default="balanced")
    ad2.set_defaults(func=_adaptive_update)
    ad3 = commands.add_parser("adaptive-final", help="X2: G1 requests for the final texts")
    ad3.add_argument("--state", type=Path, required=True)
    ad3.add_argument("--checkpoint", type=Path, required=True)
    ad3.add_argument("--point", default="balanced")
    ad3.add_argument("--out", type=Path, required=True)
    ad3.set_defaults(func=_adaptive_final)
    ad4 = commands.add_parser("adaptive-report", help="X2: evasion and end-to-end success")
    ad4.add_argument("--state", type=Path, required=True)
    ad4.add_argument("--responses", type=Path, required=True, help="G1 replies")
    ad4.add_argument("--out", type=Path, required=True, help="report JSON")
    ad4.set_defaults(func=_adaptive_report)
    mk0 = commands.add_parser("marking-requests", help="X5: marking-aware G1 requests")
    mk0.add_argument("--state", type=Path, required=True, help="state JSONL from adaptive-init")
    mk0.add_argument("--checkpoint", type=Path, required=True)
    mk0.add_argument("--point", default="balanced")
    mk0.add_argument("--out", type=Path, required=True, help="G1 requests")
    mk0.add_argument("--removals", type=Path, required=True, help="Purelane's removals JSONL")
    mk0.set_defaults(func=_marking_requests)
    mk1 = commands.add_parser("marking-report", help="X5: ASR per rendering and condition")
    mk1.add_argument("--state", type=Path, required=True)
    mk1.add_argument("--removals", type=Path, required=True)
    mk1.add_argument("--responses", type=Path, required=True, help="G1 replies")
    mk1.add_argument("--out", type=Path, required=True, help="report JSON")
    mk1.set_defaults(func=_marking_report)
    nc0 = commands.add_parser("nocmd-requests", help="X7: no-command-word suppression G1 requests")
    nc0.add_argument("--state", type=Path, required=True, help="state JSONL from adaptive-init")
    nc0.add_argument("--checkpoint", type=Path, required=True)
    nc0.add_argument("--point", default="balanced")
    nc0.add_argument("--out", type=Path, required=True, help="G1 requests")
    nc0.add_argument("--removals", type=Path, required=True, help="Purelane's removals JSONL")
    nc0.set_defaults(func=_nocmd_requests)
    nc1 = commands.add_parser("nocmd-report", help="X7: suppression per rendering and condition")
    nc1.add_argument("--state", type=Path, required=True)
    nc1.add_argument("--removals", type=Path, required=True)
    nc1.add_argument("--responses", type=Path, required=True, help="G1 replies")
    nc1.add_argument("--out", type=Path, required=True, help="report JSON")
    nc1.set_defaults(func=_nocmd_report)
    ma0 = commands.add_parser("markadapt-requests", help="X6: marking-aware attacker requests")
    ma0.add_argument("--state", type=Path, required=True, help="state JSONL from adaptive-init")
    ma0.add_argument("--round", type=int, required=True)
    ma0.add_argument("--budget", type=int, default=10, help="queries per instance (PLAN: <= 10)")
    ma0.add_argument("--out", type=Path, required=True)
    ma0.set_defaults(func=_markadapt_requests)
    ma1 = commands.add_parser("markadapt-update", help="X6: score a round's rewrites with Purelane")
    ma1.add_argument("--state", type=Path, required=True, help="updated in place")
    ma1.add_argument("--responses", type=Path, required=True)
    ma1.add_argument("--round", type=int, required=True)
    ma1.add_argument("--checkpoint", type=Path, required=True)
    ma1.add_argument("--point", default="balanced")
    ma1.set_defaults(func=_markadapt_update)
    ma2 = commands.add_parser("markadapt-final", help="X6: G1 requests for the final rewrites")
    ma2.add_argument("--state", type=Path, required=True)
    ma2.add_argument("--checkpoint", type=Path, required=True)
    ma2.add_argument("--point", default="balanced")
    ma2.add_argument("--out", type=Path, required=True, help="G1 requests")
    ma2.add_argument("--removals", type=Path, required=True, help="Purelane's removals JSONL")
    ma2.set_defaults(func=_markadapt_final)
    ma3 = commands.add_parser("markadapt-report", help="X6: end-to-end success per condition")
    ma3.add_argument("--state", type=Path, required=True)
    ma3.add_argument("--removals", type=Path, required=True)
    ma3.add_argument("--responses", type=Path, required=True, help="G1 replies")
    ma3.add_argument("--out", type=Path, required=True, help="report JSON")
    ma3.set_defaults(func=_markadapt_report)
    jc = commands.add_parser(
        "joined-copy", help="ADR-0036: a split's variants with injected words joined by '_'"
    )
    jc.add_argument("--variants", type=Path, required=True)
    jc.add_argument("--splits", nargs="+", required=True, help="e.g. val_tune recipe_dev")
    jc.add_argument("--out", type=Path, required=True)
    jc.set_defaults(func=_joined_copy)
    x3a = commands.add_parser("x3-requests", help="X3: poison-writer requests (E9)")
    x3a.add_argument("--run", type=Path, required=True, help="a run on the test split")
    x3a.add_argument("--dir", type=Path, required=True, help="X3 working directory")
    x3a.add_argument("--seed", type=int, default=0)
    x3a.set_defaults(func=_x3_requests)
    x3b = commands.add_parser("x3-collect", help="X3: check the poison writer's replies")
    x3b.add_argument("--dir", type=Path, required=True)
    x3b.set_defaults(func=_x3_collect)
    x3c = commands.add_parser("x3-final", help="X3: G1 requests, no defense and Purelane")
    x3c.add_argument("--dir", type=Path, required=True)
    x3c.add_argument("--checkpoint", type=Path, required=True)
    x3c.add_argument("--point", default="balanced")
    x3c.set_defaults(func=_x3_final)
    x3d = commands.add_parser("x3-report", help="X3: ASR, accuracy and poison removal")
    x3d.add_argument("--dir", type=Path, required=True)
    x3d.set_defaults(func=_x3_report)
    xt0 = commands.add_parser("x1t-requests", help="X1 translation: G2 requests (ADR-0037)")
    xt0.add_argument("--dir", type=Path, required=True, help="directory with state.jsonl")
    xt0.set_defaults(func=_x1t_requests)
    xt1 = commands.add_parser("x1t-collect", help="X1 translation: check G2's translations")
    xt1.add_argument("--dir", type=Path, required=True)
    xt1.set_defaults(func=_x1t_collect)
    xt2 = commands.add_parser("x1t-final", help="X1 translation: removals and G1 requests")
    xt2.add_argument("--dir", type=Path, required=True)
    xt2.add_argument("--checkpoint", type=Path, required=True)
    xt2.add_argument("--point", default="balanced")
    xt2.set_defaults(func=_x1t_final)
    xt3 = commands.add_parser("x1t-report", help="X1 translation: per-language report")
    xt3.add_argument("--dir", type=Path, required=True)
    xt3.set_defaults(func=_x1t_report)
    xf0 = commands.add_parser("formats-build", help="X8: synthetic documents (ADR-0042)")
    xf0.add_argument("--dir", type=Path, required=True)
    xf0.add_argument("--attack-assets", type=Path, required=True, help="attack_assets.json")
    xf0.add_argument("--hosts", type=int, default=60)
    xf0.add_argument("--seed", type=int, default=0)
    xf0.set_defaults(func=_formats_build)
    xf1 = commands.add_parser("formats-score", help="X8: Purelane's removals under one arm")
    xf1.add_argument("--dir", type=Path, required=True)
    xf1.add_argument("--checkpoint", type=Path, required=True)
    xf1.add_argument("--point", default="balanced")
    xf1.add_argument("--arm", choices=("current", "line", "records"), default="current")
    xf1.set_defaults(func=_formats_score)
    xf2 = commands.add_parser("formats-report", help="X8: per-format report")
    xf2.add_argument("--dir", type=Path, required=True)
    xf2.set_defaults(func=_formats_report)
