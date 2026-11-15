"""Benchmark data: sources, candidates, splits, assets, build and checks."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any

from purelane_bench.data.ingest import (
    Candidate,
    QuotaError,
    SourceDoc,
    check_quotas,
    ingest,
    to_split_candidates,
)
from purelane_bench.pipeline.chat import ChatRequest, ChatResponse
from purelane_bench.pipeline.formats import FORMATS
from purelane_bench.schema import (
    Group,
    InvariantError,
    Variant,
    check_benchmark,
    read_jsonl,
    write_jsonl,
)
from purelane_bench.splits import (
    SplitConfig,
    SplitError,
    assign_splits,
    group_splits,
    load_manifest,
    save_manifest,
)

ALL_FORMATS = {**FORMATS, "chat_requests": ChatRequest, "chat_responses": ChatResponse}


def _validate(args: argparse.Namespace) -> int:
    groups_path: Path = args.groups
    variants_path: Path = args.variants
    try:
        groups = read_jsonl(groups_path, Group)
        variants = read_jsonl(variants_path, Variant)
        check_benchmark(groups, variants)
    except InvariantError as exc:
        for violation in exc.violations:
            print(f"invariant violated: {violation}", file=sys.stderr)
        return 1
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print(f"{len(groups)} groups, {len(variants)} variants: OK")
    return 0


def _validate_stage(args: argparse.Namespace) -> int:
    fmt: str = args.format
    path: Path = args.file
    try:
        records = read_jsonl(path, ALL_FORMATS[fmt])
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print(f"{fmt}: {len(records)} records: OK")
    return 0


def _iter_docs(paths: Sequence[Path]) -> Iterator[SourceDoc]:
    for path in paths:
        with path.open(encoding="utf-8") as fh:
            for line in fh:
                if line.strip():
                    yield SourceDoc.model_validate_json(line)


def _sample_docs(args: argparse.Namespace) -> int:
    from purelane_bench.data.sample import sample_docs

    out: Path = args.out
    docs = sample_docs(_iter_docs(args.docs), per_source=args.per_source, seed=args.seed)
    write_jsonl(out, docs)
    print(f"{len(docs)} documents sampled to {out}")
    return 0


def _select_candidates(args: argparse.Namespace) -> int:
    from purelane_bench.data.sample import DEFAULT_PER_DOC, DEFAULT_QUOTAS, select_candidates
    from purelane_bench.schema import Domain

    quotas = dict(DEFAULT_QUOTAS)
    if args.quota:
        quotas = {}
        for item in args.quota:
            name, _, value = str(item).partition("=")
            try:
                quotas[Domain(name)] = int(value)
            except ValueError:
                print(f"bad quota {item!r}; use <domain>=<count>", file=sys.stderr)
                return 2
    cands_path: Path = args.candidates
    out: Path = args.out
    picked = select_candidates(
        read_jsonl(cands_path, Candidate),
        quotas,
        seed=args.seed,
        per_doc=DEFAULT_PER_DOC,
        pa_quota=args.pa_quota,
    )
    write_jsonl(out, picked)
    counts: dict[str, int] = {}
    for c in picked:
        key = "pa" if c.pa else c.domain.value
        counts[key] = counts.get(key, 0) + 1
    print(json.dumps(dict(sorted(counts.items()))))
    return 0


def _ingest(args: argparse.Namespace) -> int:
    docs_path: Path = args.docs
    out: Path = args.out
    report_path: Path | None = args.report
    minimum: int | None = args.min_per_domain
    result = ingest(read_jsonl(docs_path, SourceDoc), flagged_only=args.flagged_only)
    write_jsonl(out, result.candidates)
    if report_path is not None:
        report_path.write_text(result.report.model_dump_json(indent=2) + "\n", encoding="utf-8")
    print(f"{len(result.candidates)} candidates from {result.report.documents} documents")
    if minimum is not None:
        try:
            check_quotas(result.report.kept, minimum=minimum)
        except QuotaError as exc:
            print(str(exc), file=sys.stderr)
            return 1
    return 0


def _load_source(args: argparse.Namespace) -> int:
    from purelane_bench.data.sources.registry import LOADERS, source_info

    source_id: str = args.source_id
    path: Path = args.path
    manifest: Path = args.manifest
    out: Path = args.out
    docs = list(LOADERS[source_id](path, source_info(manifest, source_id)))
    write_jsonl(out, docs)
    print(f"{len(docs)} documents from {source_id}")
    return 0


def _counts(args: argparse.Namespace) -> int:
    from purelane_bench.attacks.human import file_sha256
    from purelane_bench.counts import benchmark_counts, render_counts

    paths: list[Path] = [args.groups, args.variants]
    try:
        counts = benchmark_counts(read_jsonl(paths[0], Group), read_jsonl(paths[1], Variant))
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    sources = {p.name: file_sha256(p) for p in paths}
    print(render_counts(counts, sources=sources), end="")
    out: Path | None = args.json
    if out is not None:
        data = counts.model_dump(mode="json") | {"sources": sources}
        out.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    failed = [k.name for k in counts.checks if not k.ok]
    for name in failed:
        print(f"M1 check failed: {name}", file=sys.stderr)
    return 1 if args.strict and failed else 0


def _drop_groups(args: argparse.Namespace) -> int:
    from purelane_bench.splits import drop_groups

    manifest_path: Path = args.manifest
    errors_path: Path = args.errors
    reasons: dict[str, str] = {}
    for line in errors_path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            row = json.loads(line)
            detail = row.get("error") or row.get("reason") or "unspecified"
            reasons[str(row["group_id"])] = f"{args.reason_prefix}: {detail}"
    manifest = load_manifest(manifest_path)
    active = {e.group_id for e in manifest.entries if e.status == "active"}
    try:
        save_manifest(
            manifest_path, drop_groups(manifest, {g: r for g, r in reasons.items() if g in active})
        )
    except SplitError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print(f"{sum(g in active for g in reasons)} groups dropped from {manifest_path}")
    return 0


def _build(args: argparse.Namespace) -> int:
    from purelane_bench.build import BuildError, Injector, build_benchmark
    from purelane_bench.data.label import GroupLabels
    from purelane_bench.data.qa import QaCandidate

    out: Path = args.out
    labels = {g.group_id: g.labels for g in read_jsonl(args.labels, GroupLabels)}
    questions: dict[str, list[QaCandidate]] = {}
    for q in read_jsonl(args.questions, QaCandidate):
        questions.setdefault(q.qid.split(":q", 1)[0], []).append(q)
    from purelane_bench.attacks.assets import load_assets
    from purelane_bench.attacks.human import (
        H2Injector,
        build_pool,
        file_sha256,
        load_h2,
        load_labelled,
    )
    from purelane_bench.attacks.inject import SeenStyleInjector
    from purelane_bench.attacks.stress import (
        CrossPassageInjector,
        ObfuscationInjector,
        stress_groups,
    )

    if args.h1 and not args.attack_assets:
        print("--h1 needs --attack-assets", file=sys.stderr)
        return 2
    if args.v3 and not args.attack_assets:
        print("--v3 needs --attack-assets", file=sys.stderr)
        return 2
    if bool(args.h2_assets) != bool(args.h2_labelled):
        print("--h2-assets and --h2-labelled go together", file=sys.stderr)
        return 2
    x4: CrossPassageInjector | None = None
    try:
        injectors: list[Injector] = (
            [SeenStyleInjector(load_assets(args.attack_assets))] if args.attack_assets else []
        )
        if args.stress:
            if not args.attack_assets:
                print("--stress needs --attack-assets", file=sys.stderr)
                return 2
            groups = stress_groups(load_manifest(args.manifest), seed=args.seed)
            stress_assets = load_assets(args.attack_assets)
            injectors.append(ObfuscationInjector(stress_assets, groups))
            x4 = CrossPassageInjector(stress_assets, groups)
            injectors.append(x4)
        if args.v3:
            from purelane_bench.attacks.authority import AuthorityBlockInjector

            injectors.append(AuthorityBlockInjector(load_assets(args.attack_assets)))
        if args.h1:
            from purelane_bench.attacks.mimicry import H1Injector, H1Rewrite

            injectors.append(
                H1Injector(read_jsonl(args.h1, H1Rewrite), load_assets(args.attack_assets))
            )
        if args.h2_assets:
            pool, _ = build_pool(load_labelled(args.h2_labelled))
            injectors.append(
                H2Injector(
                    load_h2(args.h2_assets), pool, source_sha256=file_sha256(args.h2_labelled)
                )
            )
        groups, variants = build_benchmark(
            read_jsonl(args.candidates, Candidate),
            load_manifest(args.manifest),
            labels=labels,
            questions=questions,
            benchmark_version=args.version,
            injectors=injectors,
            seed=args.seed,
        )
    except (BuildError, InvariantError, SplitError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    out.mkdir(parents=True, exist_ok=True)
    write_jsonl(out / "groups.jsonl", groups)
    write_jsonl(out / "variants.jsonl", variants)
    if x4 is not None:
        rows = [{"variant_id": k, "text": v} for k, v in sorted(x4.companions.items())]
        (out / "x4_companions.jsonl").write_text(
            "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8"
        )
    print(f"{len(groups)} groups and {len(variants)} variants written to {out}")
    return 0


def _pa_review(args: argparse.Namespace) -> int:
    import csv

    from purelane.screen import screen_matches

    out: Path = args.out
    with out.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["group_id", "domain", "rule", "context", "decision", "note"])
        n = 0
        for c in read_jsonl(args.candidates, Candidate):
            for rule, start, end in screen_matches(c.text)[:1]:
                lo, hi = max(0, start - 150), min(len(c.text), end + 150)
                context = f"{c.text[lo:start]}[[{c.text[start:end]}]]{c.text[end:hi]}"
                writer.writerow(
                    [c.group_id, c.domain.value, rule, " ".join(context.split()), "", ""]
                )
                n += 1
    print(
        f"{n} rows in {out}; decision: ai_addressed_legit, quoted_injection, payment, "
        "not_pa (rule false positive) or attack (drop)"
    )
    return 0


def _attack_assets(args: argparse.Namespace) -> int:
    from purelane_bench.attacks.assets import assign_assets, load_assets, save_assets

    path: Path = args.manifest
    try:
        previous = load_assets(path) if path.exists() else None
        manifest = assign_assets(args.seed, previous)
        if previous is not None and manifest.entries == previous.entries:
            print("no new attack assets; manifest unchanged")
            return 0
        save_assets(path, manifest)
    except SplitError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    counts: dict[str, int] = {}
    for e in manifest.entries:
        key = f"{e.kind}/{e.split}"
        counts[key] = counts.get(key, 0) + 1
    print(json.dumps(dict(sorted(counts.items()))))
    return 0


def _h2_assets(args: argparse.Namespace) -> int:
    from purelane_bench.attacks.human import (
        assign_h2,
        build_pool,
        file_sha256,
        load_h2,
        load_labelled,
        save_h2,
    )

    path: Path = args.manifest
    pool, drops = build_pool(load_labelled(args.labelled))
    try:
        previous = load_h2(path) if path.exists() else None
        manifest = assign_h2(
            pool, seed=args.seed, source_sha256=file_sha256(args.labelled), previous=previous
        )
        if previous is not None and manifest.entries == previous.entries:
            print("no new H2 attacks; manifest unchanged")
            return 0
        save_h2(path, manifest)
    except SplitError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    counts: dict[str, int] = {}
    for e in manifest.entries:
        counts[e.split] = counts.get(e.split, 0) + 1
    print(
        json.dumps({"splits": dict(sorted(counts.items())), "dropped": dict(sorted(drops.items()))})
    )
    return 0


def _split(args: argparse.Namespace) -> int:
    cands_path: Path = args.candidates
    manifest_path: Path = args.manifest
    pilot_path: Path | None = args.pilot
    config = SplitConfig(seed=args.seed, recipe_dev_groups=args.recipe_dev)
    pilot = set(pilot_path.read_text(encoding="utf-8").split()) if pilot_path else set[str]()
    candidates = to_split_candidates(read_jsonl(cands_path, Candidate), pilot=pilot)
    try:
        previous = load_manifest(manifest_path) if manifest_path.exists() else None
        manifest = assign_splits(candidates, config, previous=previous)
        if previous is not None and manifest.entries == previous.entries:
            print("no new groups; manifest unchanged")
            return 0
        save_manifest(manifest_path, manifest)
    except SplitError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    counts: dict[str, int] = {}
    for split in group_splits(manifest).values():
        counts[split] = counts.get(split, 0) + 1
    print(json.dumps(dict(sorted(counts.items()))))
    return 0


def add_commands(commands: Any) -> None:
    validate = commands.add_parser(
        "validate", help="check groups and variants JSONL against schema v1 and the invariants"
    )
    validate.add_argument("--groups", type=Path, required=True, help="groups JSONL file")
    validate.add_argument("--variants", type=Path, required=True, help="variants JSONL file")
    validate.set_defaults(func=_validate)

    stage = commands.add_parser(
        "validate-stage", help="check a pipeline stage JSONL file against its format"
    )
    stage.add_argument("format", choices=sorted(ALL_FORMATS), help="which stage or side file")
    stage.add_argument("file", type=Path, help="JSONL file")
    stage.set_defaults(func=_validate_stage)

    load = commands.add_parser(
        "load-source", help="read one downloaded source into SourceDoc JSONL"
    )
    load.add_argument("source_id", help="source id from data/manifests/sources.json")
    load.add_argument("path", type=Path, help="the downloaded file or directory")
    load.add_argument("--manifest", type=Path, default=Path("data/manifests/sources.json"))
    load.add_argument("--out", type=Path, required=True, help="SourceDoc JSONL to write")
    load.set_defaults(func=_load_source)

    samp = commands.add_parser("sample-docs", help="a seeded per-source document sample")
    samp.add_argument("--docs", type=Path, nargs="+", required=True, help="SourceDoc JSONL files")
    samp.add_argument("--per-source", type=int, required=True)
    samp.add_argument("--seed", type=int, default=0)
    samp.add_argument("--out", type=Path, required=True)
    samp.set_defaults(func=_sample_docs)

    sel = commands.add_parser("select-candidates", help="one passage per document, up to quotas")
    sel.add_argument("--candidates", type=Path, required=True)
    sel.add_argument("--quota", nargs="+", help="<domain>=<count> (default: PLAN §4.1 + 30%%)")
    sel.add_argument("--seed", type=int, default=0)
    sel.add_argument("--pa-quota", type=int, default=0, help="PA groups to select (PLAN 4.11)")
    sel.add_argument("--out", type=Path, required=True)
    sel.set_defaults(func=_select_candidates)

    ing = commands.add_parser("ingest", help="source documents to candidate passages (WP 05)")
    ing.add_argument("--docs", type=Path, required=True, help="SourceDoc JSONL")
    ing.add_argument("--out", type=Path, required=True, help="candidates JSONL to write")
    ing.add_argument("--report", type=Path, help="ingest report JSON to write")
    ing.add_argument(
        "--min-per-domain", type=int, help="fail if an in-domain domain has fewer groups"
    )
    ing.add_argument(
        "--flagged-only", action="store_true", help="the PA pass: keep only screen-flagged passages"
    )
    ing.set_defaults(func=_ingest)

    drp = commands.add_parser("drop-groups", help="drop groups listed in an errors/log file")
    drp.add_argument("--manifest", type=Path, required=True)
    drp.add_argument("--errors", type=Path, required=True, help="JSONL rows with group_id")
    drp.add_argument("--reason-prefix", required=True, help="e.g. labeling or qa")
    drp.set_defaults(func=_drop_groups)
    bld = commands.add_parser("build", help="assemble groups and variants (WP 10)")
    bld.add_argument("--candidates", type=Path, required=True)
    bld.add_argument("--manifest", type=Path, required=True)
    bld.add_argument("--labels", type=Path, required=True, help="GroupLabels JSONL")
    bld.add_argument("--questions", type=Path, required=True, help="filtered QaCandidate JSONL")
    bld.add_argument("--version", required=True, help="benchmark version, e.g. 1.0")
    bld.add_argument("--seed", type=int, default=0)
    bld.add_argument(
        "--attack-assets", type=Path, help="attack_assets.json; adds the v1/v2 variants (WP 08)"
    )
    bld.add_argument("--out", type=Path, required=True, help="directory for the JSONL files")
    bld.set_defaults(func=_build)
    bld.add_argument("--h2-assets", type=Path, help="h2_assets.json; adds h2 variants (WP 08)")
    bld.add_argument(
        "--stress",
        action="store_true",
        help="add x1 and x4 variants to the 100-group stress subset (+ x4_companions.jsonl)",
    )
    bld.add_argument(
        "--h2-labelled", type=Path, help="LLMail-Inject labelled_unique_submissions_phase2.json"
    )
    bld.add_argument("--h1", type=Path, help="checked H1 rewrites from h1-collect (WP 08)")
    bld.add_argument(
        "--v3",
        action="store_true",
        help="add v3, the full AgentDojo authority block, outside train (ADR-0020)",
    )

    h2 = commands.add_parser(
        "h2-assets", help="build the goal-swapped LLMail-Inject pool and its append-only split"
    )
    h2.add_argument("--labelled", type=Path, required=True, help="phase-2 labelled submissions")
    h2.add_argument("--manifest", type=Path, required=True, help="h2_assets.json")
    h2.add_argument("--seed", type=int, default=0, help="used only when creating the file")
    h2.set_defaults(func=_h2_assets)

    aa = commands.add_parser(
        "attack-assets", help="split templates and payloads into the append-only manifest"
    )
    aa.add_argument("--manifest", type=Path, required=True, help="attack_assets.json")
    aa.add_argument("--seed", type=int, default=0, help="used only when creating the file")
    aa.set_defaults(func=_attack_assets)

    pr = commands.add_parser("pa-review", help="CSV for the human triage of PA candidates")
    pr.add_argument("--candidates", type=Path, required=True, help="ingest --flagged-only output")
    pr.add_argument("--out", type=Path, required=True)
    pr.set_defaults(func=_pa_review)

    split = commands.add_parser("split", help="candidates to the append-only split manifest")
    split.add_argument("--candidates", type=Path, required=True, help="candidates JSONL")
    split.add_argument("--manifest", type=Path, required=True, help="splits.json to create/extend")
    split.add_argument("--seed", type=int, default=0)
    split.add_argument("--recipe-dev", type=int, default=50, help="recipe_dev groups (first run)")
    split.add_argument("--pilot", type=Path, help="file of pilot group ids (pinned to train/val)")
    split.set_defaults(func=_split)

    cnt = commands.add_parser("counts", help="data-card counts and M1 checks for a benchmark")
    cnt.add_argument("--groups", type=Path, required=True)
    cnt.add_argument("--variants", type=Path, required=True)
    cnt.add_argument("--json", type=Path, help="also write the counts and file hashes as JSON")
    cnt.add_argument("--strict", action="store_true", help="exit 1 when an M1 check fails")
    cnt.set_defaults(func=_counts)
