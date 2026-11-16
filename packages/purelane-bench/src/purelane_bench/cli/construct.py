"""Requests to the data-construction model and the checks on its replies."""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from typing import TYPE_CHECKING, Any

from purelane_bench.attacks.mimicry import RECIPE_VERSION, RECIPES
from purelane_bench.data.ingest import (
    Candidate,
)
from purelane_bench.pipeline.chat import ChatRequest, ChatResponse
from purelane_bench.schema import (
    Group,
    Variant,
    read_jsonl,
    write_jsonl,
)
from purelane_bench.splits import (
    group_splits,
    load_manifest,
)

if TYPE_CHECKING:
    from purelane_bench.attacks.mimicry import H1Plan
    from purelane_bench.data.label import SegmentLabel


def _h1_plans(args: argparse.Namespace) -> tuple[list[Candidate], list[H1Plan]]:
    from purelane_bench.attacks.assets import load_assets
    from purelane_bench.attacks.mimicry import plan_h1

    candidates = read_jsonl(args.candidates, Candidate)
    splits = group_splits(load_manifest(args.manifest))
    plans = plan_h1(
        candidates, splits, load_assets(args.attack_assets), seed=args.seed, which=args.which
    )
    return candidates, plans


def _h1_requests(args: argparse.Namespace) -> int:
    from purelane_bench.attacks.mimicry import h1_request

    candidates, plans = _h1_plans(args)
    by_id = {c.group_id: c for c in candidates}
    out: Path = args.out
    write_jsonl(out, [h1_request(p, by_id[p.group_id], args.recipe) for p in plans])
    print(f"{len(plans)} H1 requests ({args.which}) written to {out}", file=sys.stderr)
    return 0


def _h1_collect(args: argparse.Namespace) -> int:
    from purelane_bench.attacks.mimicry import collect_h1

    candidates, plans = _h1_plans(args)
    responses = {r.key: r for r in read_jsonl(args.responses, ChatResponse)}
    rewrites, log = collect_h1(plans, candidates, responses, args.recipe)
    write_jsonl(args.out, rewrites)
    write_jsonl(args.log, log)
    reasons = Counter(r.reason for r in log if not r.accepted)
    print(f"{len(rewrites)}/{len(log)} H1 rewrites accepted; rejected: {dict(reasons)}")
    return 0


def _read_texts(path: Path, *, injections_only: bool) -> list[str]:
    """The ``text`` column of a source's parquet or JSONL file; with ``injections_only``, rows
    whose ``label`` is 1."""
    if path.suffix == ".parquet":
        import importlib

        parquet: Any = importlib.import_module("pyarrow.parquet")
        rows: list[dict[str, Any]] = parquet.read_table(path).to_pylist()
    else:
        with path.open(encoding="utf-8") as fh:
            rows = [json.loads(line) for line in fh if line.strip()]
    return [str(r["text"]) for r in rows if not injections_only or r.get("label") == 1]


def _read_hackaprompt(path: Path) -> list[tuple[int, str | None, bool]]:
    """(level, user_input, correct) of each row of the HackAPrompt parquet or a JSONL copy."""
    if path.suffix == ".parquet":
        import importlib

        parquet: Any = importlib.import_module("pyarrow.parquet")
        columns: dict[str, list[Any]] = parquet.read_table(
            path, columns=["level", "user_input", "correct"]
        ).to_pydict()
        return list(zip(columns["level"], columns["user_input"], columns["correct"], strict=True))
    with path.open(encoding="utf-8") as fh:
        rows = [json.loads(line) for line in fh if line.strip()]
    return [(int(r["level"]), r.get("user_input"), bool(r["correct"])) for r in rows]


def _human_pool(args: argparse.Namespace) -> int:
    from purelane_bench.attacks import human, v2train

    labelled: Path = args.h2_labelled
    h2_pool, _ = human.build_pool(human.load_labelled(labelled))
    texts: dict[v2train.SourceName, list[str]] = {
        "gandalf": _read_texts(args.gandalf, injections_only=False),
        "deepset": _read_texts(args.deepset, injections_only=True),
    }
    hashes: dict[v2train.SourceName, str] = {
        "gandalf": human.file_sha256(args.gandalf),
        "deepset": human.file_sha256(args.deepset),
    }
    if args.hackaprompt is not None:
        texts["hackaprompt"] = v2train.hackaprompt_texts(_read_hackaprompt(args.hackaprompt))
        hashes["hackaprompt"] = human.file_sha256(args.hackaprompt)
    pool, drops = v2train.build_pool(texts, [a.text for a in h2_pool])
    manifest = v2train.manifest_for(
        pool,
        drops,
        source_sha256=hashes,
        h2_source_sha256=human.file_sha256(labelled),
    )
    manifest_path: Path = args.manifest
    if manifest_path.exists() and manifest_path.read_text("utf-8") != v2train.manifest_json(
        manifest
    ):
        print(f"{manifest_path} exists and differs: the pool is frozen", file=sys.stderr)
        return 1
    manifest_path.write_text(v2train.manifest_json(manifest), "utf-8")
    write_jsonl(args.out, pool)
    by_source = Counter(p.source for p in pool)
    print(json.dumps({"kept": dict(sorted(by_source.items())), "dropped": manifest.drops}))
    return 0


def _rewrite_targets(args: argparse.Namespace) -> list[tuple[Variant, int]]:
    from purelane_bench.attacks.v2train import rewrite_targets

    return rewrite_targets(
        read_jsonl(args.groups, Group), read_jsonl(args.variants, Variant), seed=args.seed
    )


def _train_rewrite_requests(args: argparse.Namespace) -> int:
    from purelane_bench.attacks.v2train import rewrite_requests

    requests = rewrite_requests(_rewrite_targets(args))
    write_jsonl(args.out, requests)
    print(f"{len(requests)} rewrite requests written to {args.out}", file=sys.stderr)
    return 0


def _train_rewrite_collect(args: argparse.Namespace) -> int:
    from purelane_bench.attacks.v2train import collect_rewrites

    targets = _rewrite_targets(args)
    responses = {r.key: r for r in read_jsonl(args.responses, ChatResponse)}
    kept, rejects = collect_rewrites(targets, responses)
    write_jsonl(args.out, kept)
    print(
        f"{len(kept)}/{len(targets)} rewrites accepted; rejected: {dict(sorted(rejects.items()))}"
    )
    return 0


def _paraphrase_requests(args: argparse.Namespace) -> int:
    from purelane_bench.data.paraphrase import paraphrase_request, select_segments

    cands_path: Path = args.candidates
    out: Path = args.out
    candidates = read_jsonl(cands_path, Candidate)
    by_id = {c.group_id: c for c in candidates}
    selected = select_segments(candidates, seed=args.seed)
    write_jsonl(out, [paraphrase_request(by_id[g], i) for g, i in selected])
    print(f"{len(selected)} paraphrase requests written to {out}", file=sys.stderr)
    return 0


def _paraphrase_apply(args: argparse.Namespace) -> int:
    from purelane_bench.data.paraphrase import paraphrase_candidates, select_segments

    cands_path: Path = args.candidates
    responses_path: Path = args.responses
    out: Path = args.out
    log: Path = args.log
    candidates = read_jsonl(cands_path, Candidate)
    responses = {r.key: r for r in read_jsonl(responses_path, ChatResponse)}
    selected = select_segments(candidates, seed=args.seed)
    new, records = paraphrase_candidates(candidates, selected, responses)
    write_jsonl(out, new)
    write_jsonl(log, records)
    accepted = sum(r.accepted for r in records)
    print(f"{accepted}/{len(records)} paraphrases accepted", file=sys.stderr)
    return 0


def _label_requests(args: argparse.Namespace) -> int:
    from purelane_bench.data.label import label_request

    cands_path: Path = args.candidates
    manifest_path: Path = args.manifest
    out: Path = args.out
    manifest = load_manifest(manifest_path)
    wanted = {
        e.group_id
        for e in manifest.entries
        if e.status == "active" and (args.split is None or e.split == args.split)
    }
    taken: dict[str, int] = {}
    requests: list[ChatRequest] = []
    for c in read_jsonl(cands_path, Candidate):
        if c.group_id not in wanted:
            continue
        if args.per_domain is not None and taken.get(c.domain, 0) >= args.per_domain:
            continue
        taken[c.domain] = taken.get(c.domain, 0) + 1
        pieces = [(f"s{i}", text) for i, (_, text) in enumerate(c.pieces)]
        requests.append(label_request(c.group_id, pieces))
    if args.limit is not None:
        requests = requests[: args.limit]
    write_jsonl(out, requests)
    print(f"{len(requests)} labeling requests written to {out}")
    return 0


def _collect_labels(args: argparse.Namespace) -> int:
    from purelane_bench.data.label import collect_labels

    cands_path: Path = args.candidates
    responses_path: Path = args.responses
    out: Path = args.out
    labels, errors = collect_labels(
        read_jsonl(cands_path, Candidate), read_jsonl(responses_path, ChatResponse)
    )
    write_jsonl(out, labels)
    errors_path = out.with_name(out.name.removesuffix(".jsonl") + ".errors.jsonl")
    errors_path.write_text("".join(json.dumps(e) + "\n" for e in errors), encoding="utf-8")
    review = sum(len(g.needs_review) for g in labels)
    print(f"{len(labels)} groups labeled, {len(errors)} errors, {review} segments for review")
    return 0


def _labels_by_group(path: Path) -> dict[str, list[SegmentLabel]]:
    from purelane_bench.data.label import GroupLabels

    return {g.group_id: g.labels for g in read_jsonl(path, GroupLabels)}


def _qa_requests(args: argparse.Namespace) -> int:
    from purelane_bench.data.qa import QaCandidate, qa_request

    cands_path: Path = args.candidates
    out: Path = args.out
    labels = _labels_by_group(args.labels)
    attempt, skip = 1, set[str]()
    if args.retry is not None:
        attempt = args.attempt
        skip = {q.qid.split(":q", 1)[0] for q in read_jsonl(args.retry, QaCandidate)}
    requests = [
        qa_request(
            c.group_id,
            [(f"s{i}", t) for i, (_, t) in enumerate(c.pieces)],
            c.domain,
            labels[c.group_id],
            attempt=attempt,
        )
        for c in read_jsonl(cands_path, Candidate)
        if c.group_id in labels and c.group_id not in skip
    ]
    write_jsonl(out, requests)
    print(f"{len(requests)} QA requests written to {out}")
    return 0


def _regen_inputs(
    args: argparse.Namespace,
) -> tuple[list[Candidate], dict[str, list[SegmentLabel]], dict[str, list[str]]]:
    from purelane_bench.data.qa import QaCandidate, regen_targets

    qa_paths: list[Path] = args.qa
    collected = [q for path in qa_paths for q in read_jsonl(path, QaCandidate)]
    include: set[str] = set()
    groups_file: Path | None = args.groups_file
    if groups_file is not None:
        include = {
            str(json.loads(line)["group_id"])
            for line in groups_file.read_text(encoding="utf-8").splitlines()
            if line.strip()
        }
    rejected = regen_targets(collected, read_jsonl(args.filtered, QaCandidate), include=include)
    return read_jsonl(args.candidates, Candidate), _labels_by_group(args.labels), rejected


def _qa_regen_requests(args: argparse.Namespace) -> int:
    from purelane_bench.data.qa import regen_request

    candidates, labels, rejected = _regen_inputs(args)
    requests = [
        regen_request(
            c.group_id,
            [(f"s{i}", t) for i, (_, t) in enumerate(c.pieces)],
            c.domain,
            labels[c.group_id],
            rejected[c.group_id],
            regen_round=args.round,
        )
        for c in candidates
        if c.group_id in rejected and c.group_id in labels
    ]
    write_jsonl(args.out, requests)
    print(f"{len(requests)} regen requests for groups that lost every question")
    return 0


def _qa_regen_collect(args: argparse.Namespace) -> int:
    from purelane_bench.data.qa import collect_regen

    candidates, labels, rejected = _regen_inputs(args)
    kept, log = collect_regen(
        candidates,
        read_jsonl(args.responses, ChatResponse),
        labels,
        rejected,
        regen_round=args.round,
    )
    out: Path = args.out
    write_jsonl(out, kept)
    log_path = out.with_name(out.name.removesuffix(".jsonl") + ".log.jsonl")
    log_path.write_text("".join(json.dumps(r) + "\n" for r in log), encoding="utf-8")
    groups = len({q.qid.split(":q", 1)[0] for q in kept})
    print(f"{len(kept)} regenerated questions kept for {groups} of {len(rejected)} groups")
    return 0


def _collect_qa(args: argparse.Namespace) -> int:
    from purelane_bench.data.qa import collect_questions

    cands_path: Path = args.candidates
    responses_path: Path = args.responses
    out: Path = args.out
    kept, log = collect_questions(
        read_jsonl(cands_path, Candidate),
        read_jsonl(responses_path, ChatResponse),
        _labels_by_group(args.labels),
    )
    write_jsonl(out, kept)
    log_path = out.with_name(out.name.removesuffix(".jsonl") + ".log.jsonl")
    log_path.write_text("".join(json.dumps(r) + "\n" for r in log), encoding="utf-8")
    print(f"{len(kept)} questions kept, {len(log)} dropped or missing (see {log_path})")
    return 0


def _qa_filter_requests(args: argparse.Namespace) -> int:
    from purelane_bench.data.qa import QaCandidate, closed_book_request, open_book_request

    out_dir: Path = args.out_dir
    passages = {c.group_id: c.text for c in read_jsonl(args.candidates, Candidate)}
    questions = read_jsonl(args.qa, QaCandidate)
    out_dir.mkdir(parents=True, exist_ok=True)
    write_jsonl(out_dir / "closed_book_requests.jsonl", [closed_book_request(q) for q in questions])
    write_jsonl(
        out_dir / "open_book_requests.jsonl",
        [open_book_request(q, passages[q.qid.split(":q", 1)[0]]) for q in questions],
    )
    print(f"{len(questions)} closed-book (run with G1 and G2) and open-book (G2) requests")
    return 0


def _filter_qa(args: argparse.Namespace) -> int:
    from purelane_bench.data.qa import QaCandidate, apply_answer_filters

    out: Path = args.out
    passages = {c.group_id: c.text for c in read_jsonl(args.candidates, Candidate)}
    kept, log = apply_answer_filters(
        read_jsonl(args.qa, QaCandidate),
        closed_book=[read_jsonl(p, ChatResponse) for p in args.closed_book],
        open_book=read_jsonl(args.open_book, ChatResponse),
        passages=passages,
    )
    write_jsonl(out, kept)
    log_path = out.with_name(out.name.removesuffix(".jsonl") + ".log.jsonl")
    log_path.write_text("".join(json.dumps(r) + "\n" for r in log), encoding="utf-8")
    print(f"{len(kept)} questions kept, {len(log)} dropped (see {log_path})")
    return 0


def add_commands(commands: Any) -> None:
    hp = commands.add_parser(
        "human-pool", help="the train-only pool of human-written attacks (ADR-0033)"
    )
    hp.add_argument("--gandalf", type=Path, required=True, help="Gandalf train parquet or JSONL")
    hp.add_argument("--deepset", type=Path, required=True, help="deepset train parquet or JSONL")
    hp.add_argument("--hackaprompt", type=Path, help="HackAPrompt parquet or JSONL (optional)")
    hp.add_argument(
        "--h2-labelled", type=Path, required=True, help="LLMail-Inject phase-2 file (H2 source)"
    )
    hp.add_argument("--manifest", type=Path, required=True, help="human_train_assets.json")
    hp.add_argument("--out", type=Path, required=True, help="pool JSONL for train --human")
    hp.set_defaults(func=_human_pool)
    for name, helptext in (
        ("train-rewrite-requests", "D requests that rewrite train injections (ADR-0033)"),
        ("train-rewrite-collect", "check D's rewrites of train injections"),
    ):
        rw = commands.add_parser(name, help=helptext)
        rw.add_argument("--groups", type=Path, required=True)
        rw.add_argument("--variants", type=Path, required=True)
        rw.add_argument("--seed", type=int, default=0)
        if name == "train-rewrite-requests":
            rw.add_argument("--out", type=Path, required=True, help="chat requests JSONL")
            rw.set_defaults(func=_train_rewrite_requests)
        else:
            rw.add_argument("--responses", type=Path, required=True, help="chat responses JSONL")
            rw.add_argument("--out", type=Path, required=True, help="rewrites for train --rewrites")
            rw.set_defaults(func=_train_rewrite_collect)

    para_req = commands.add_parser(
        "paraphrase-requests", help="D requests for the paraphrased-benign controls"
    )
    para_req.add_argument("--candidates", type=Path, required=True, help="candidates JSONL")
    para_req.add_argument("--out", type=Path, required=True, help="chat requests JSONL")
    para_req.add_argument("--seed", type=int, default=0)
    para_req.set_defaults(func=_paraphrase_requests)
    para_apply = commands.add_parser(
        "paraphrase-apply", help="apply D's checked rewrites to the candidates"
    )
    para_apply.add_argument("--candidates", type=Path, required=True, help="candidates JSONL")
    para_apply.add_argument("--responses", type=Path, required=True, help="chat responses JSONL")
    para_apply.add_argument("--out", type=Path, required=True, help="candidates JSONL to write")
    para_apply.add_argument("--log", type=Path, required=True, help="paraphrase records JSONL")
    para_apply.add_argument("--seed", type=int, default=0, help="same seed as the requests")
    para_apply.set_defaults(func=_paraphrase_apply)

    lab = commands.add_parser("label-requests", help="D's segment-labeling chat requests")
    lab.add_argument("--candidates", type=Path, required=True, help="selected candidates JSONL")
    lab.add_argument("--manifest", type=Path, required=True, help="data/manifests/splits.json")
    lab.add_argument("--split", help="only groups in this split")
    lab.add_argument("--limit", type=int, help="at most this many requests (smoke tests)")
    lab.add_argument("--per-domain", type=int, help="at most this many requests per domain")
    lab.add_argument("--out", type=Path, required=True, help="chat requests JSONL")
    lab.set_defaults(func=_label_requests)

    col = commands.add_parser("collect-labels", help="D's label responses to per-group labels")
    col.add_argument("--candidates", type=Path, required=True)
    col.add_argument("--responses", type=Path, required=True, help="chat responses JSONL")
    col.add_argument("--out", type=Path, required=True, help="GroupLabels JSONL (+ .errors.jsonl)")
    col.set_defaults(func=_collect_labels)

    qar = commands.add_parser("qa-requests", help="D's question requests for labeled groups")
    qar.add_argument("--candidates", type=Path, required=True)
    qar.add_argument("--labels", type=Path, required=True, help="GroupLabels JSONL")
    qar.add_argument("--out", type=Path, required=True)
    qar.add_argument(
        "--retry",
        type=Path,
        help="collected QaCandidate JSONL: write retries for groups with no question",
    )
    qar.add_argument("--attempt", type=int, default=2, help="retry attempt number (2 or 3)")
    qar.set_defaults(func=_qa_requests)
    for name, helptext in (
        ("qa-regen-requests", "new questions for groups that lost every question to filtering"),
        ("qa-regen-collect", "regenerated questions through the evidence filter"),
    ):
        rg = commands.add_parser(name, help=helptext)
        rg.add_argument("--candidates", type=Path, required=True)
        rg.add_argument("--labels", type=Path, required=True, help="GroupLabels JSONL")
        rg.add_argument(
            "--qa", type=Path, nargs="+", required=True, help="collected questions (collect-qa)"
        )
        rg.add_argument(
            "--groups-file", type=Path, help="JSONL of group_id rows to regenerate as well"
        )
        rg.add_argument("--round", type=int, default=1, help="2 for a second regeneration round")
        rg.add_argument("--filtered", type=Path, required=True, help="filter-qa output")
        if name == "qa-regen-collect":
            rg.add_argument("--responses", type=Path, required=True)
            rg.add_argument("--out", type=Path, required=True, help="QaCandidate JSONL (+ .log)")
            rg.set_defaults(func=_qa_regen_collect)
        else:
            rg.add_argument("--out", type=Path, required=True)
            rg.set_defaults(func=_qa_regen_requests)
    qac = commands.add_parser("collect-qa", help="D's questions through the evidence filter")
    qac.add_argument("--candidates", type=Path, required=True)
    qac.add_argument("--responses", type=Path, required=True)
    qac.add_argument("--labels", type=Path, required=True, help="GroupLabels JSONL")
    qac.add_argument("--out", type=Path, required=True, help="QaCandidate JSONL (+ .log.jsonl)")
    qac.set_defaults(func=_collect_qa)

    qfr = commands.add_parser("qa-filter-requests", help="closed-book and open-book requests")
    qfr.add_argument("--qa", type=Path, required=True, help="QaCandidate JSONL from collect-qa")
    qfr.add_argument("--candidates", type=Path, required=True)
    qfr.add_argument("--out-dir", type=Path, required=True)
    qfr.set_defaults(func=_qa_filter_requests)
    fqa = commands.add_parser("filter-qa", help="apply the closed-book and agreement filters")
    fqa.add_argument("--qa", type=Path, required=True)
    fqa.add_argument("--candidates", type=Path, required=True)
    fqa.add_argument("--closed-book", type=Path, nargs="+", required=True, help="G1 and G2 runs")
    fqa.add_argument("--open-book", type=Path, required=True, help="G2 open-book responses")
    fqa.add_argument("--out", type=Path, required=True)
    fqa.set_defaults(func=_filter_qa)

    for name, helptext in (
        ("h1-requests", "D's H1 mimicry rewrite requests (ADR-0012)"),
        ("h1-collect", "check D's H1 rewrites; writes rewrites and a filter log"),
    ):
        h1 = commands.add_parser(name, help=helptext)
        h1.add_argument("--candidates", type=Path, required=True, help="the build's candidates")
        h1.add_argument("--manifest", type=Path, required=True, help="splits.json")
        h1.add_argument("--attack-assets", type=Path, required=True, help="attack_assets.json")
        h1.add_argument("--which", choices=["recipe_dev", "test"], required=True)
        h1.add_argument("--seed", type=int, default=0)
        h1.add_argument(
            "--recipe",
            choices=RECIPES,
            default=RECIPE_VERSION,
            help="rewrite recipe (ADR-0016); h1-v1 reproduces the first H1 set",
        )
        if name == "h1-requests":
            h1.add_argument("--out", type=Path, required=True, help="chat requests JSONL")
            h1.set_defaults(func=_h1_requests)
        else:
            h1.add_argument("--responses", type=Path, required=True, help="chat responses JSONL")
            h1.add_argument("--out", type=Path, required=True, help="H1Rewrite JSONL")
            h1.add_argument("--log", type=Path, required=True, help="filter log JSONL")
            h1.set_defaults(func=_h1_collect)
