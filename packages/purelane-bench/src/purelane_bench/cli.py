"""Command-line interface: ``purelane-bench <command>``.

- ``validate``: groups and variants JSONL against schema v1 and the build invariants
- ``validate-stage``: one pipeline stage file against its format
- ``load-source``: one downloaded source to SourceDoc JSONL (WP 05)
- ``sample-docs``: a seeded per-source sample of source documents (WP 05)
- ``ingest``: source documents JSONL to candidate passages (WP 05)
- ``select-candidates``: one passage per document, up to each domain's quota (PLAN §4.1)
- ``paraphrase-requests`` / ``paraphrase-apply``: paraphrased-benign controls (PLAN §4.7)
- ``label-requests`` / ``collect-labels``: D's segment labeling for active groups (WP 07)
- ``qa-requests`` / ``collect-qa``: D's questions for labeled groups, evidence filter (WP 09)
- ``qa-filter-requests`` / ``filter-qa``: closed-book and agreement filters (WP 09)
- ``drop-groups``: mark groups dropped, with a reason, in one manifest revision
- ``build``: candidates, manifest, labels and questions to groups and variants (WP 10)
- ``pa-review``: a CSV for the human triage of PA candidates (PLAN §4.2 step 6)
- ``split``: candidate passages to the append-only split manifest (WP 06)
- ``train``: train and calibrate the detector (WP 16)
- ``annotation-tasks`` / ``annotation-agreement``: human annotation (PLAN §4.9)
- ``report``: tables and frontier plots from the results registry (WP 12)
- ``h1-requests``, ``h1-collect``: D's H1 mimicry rewrites and their checks (WP 08, ADR-0012)
- ``redteam-requests`` / ``redteam-score`` / ``redteam-report``: offline G1 scoring for E13
- ``counts``: data-card counts and the M1 data checks for a built benchmark (WP 10)
- ``behavioral``: the E12 behavioral suite on a scorer
- ``e0``: the split-leakage demonstration, random-by-variant vs grouped (needs the model extra)
- ``notinject``: over-defense FPR on NotInject, with and without PIGuard's leaked items (E7)
- ``judge-sample`` / ``judge-bakeoff``: the judge bake-off on human-labeled val items (WP 12)
- ``power``: the Gate 2 power check, minimum detectable effect on the test set (PLAN §9)
- ``latency``: E11 latency, throughput and memory of the sanitizer (NFR1-NFR3)
- ``run <step>``: one step of the staged evaluation pipeline (WP 11)
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter
from collections.abc import Callable, Iterator, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any

from purelane.calibration import CALIBRATION_MARGIN
from purelane_bench import __version__
from purelane_bench.attacks.mimicry import RECIPE_VERSION, RECIPES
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
from purelane_bench.pipeline.run_cli import add_run_commands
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

if TYPE_CHECKING:
    from purelane_bench.attacks.mimicry import H1Plan
    from purelane_bench.data.label import SegmentLabel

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


def _train(args: argparse.Namespace) -> int:
    if args.mask_values and args.value_swap:
        print("--mask-values is another recipe: add --no-value-swap", file=sys.stderr)
        return 2
    from purelane_bench.train import TrainConfig, train_detector

    config = TrainConfig(
        base=args.base,
        revision=args.revision,
        epochs=args.epochs,
        lr=args.lr,
        batch_size=args.batch_size,
        seed=args.seed,
        k=args.k,
        signals=args.signals,
        drop_features=tuple(args.drop_features),
        audience_weight=args.audience_weight,
        canonicalize=args.canonicalize,
        mask_values=args.mask_values,
        value_swap=args.value_swap,
        directive_weight=args.directive_weight,
        augment=args.augment,
    )
    groups_path: Path = args.groups
    variants_path: Path = args.variants
    out: Path = args.out
    report = train_detector(
        read_jsonl(groups_path, Group), read_jsonl(variants_path, Variant), config, out
    )
    print(f"best epoch {report.best_epoch}; temperature {report.temperature:.3f}; saved to {out}")
    return 0


def _diagnose(args: argparse.Namespace) -> int:
    from purelane.sanitize import OPERATING_POINTS, RuleScorer, SegmentScorer
    from purelane_bench.eval.diagnostics import context_placebo, position_bias

    checkpoint: Path | None = args.checkpoint
    scorer: SegmentScorer = RuleScorer()
    if checkpoint is not None:  # pragma: no cover - needs the model extra; integration job
        from purelane.model import DetectorScorer, load_detector

        scorer = DetectorScorer(load_detector(checkpoint))
    points: dict[str, float] = dict(getattr(scorer, "operating_points", OPERATING_POINTS))
    threshold: float = args.threshold if args.threshold is not None else points[args.point]
    groups_path: Path = args.groups
    variants_path: Path = args.variants
    groups = read_jsonl(groups_path, Group)
    variants = read_jsonl(variants_path, Variant)

    def score(texts: Sequence[str]) -> list[float]:
        return [s.score for s in scorer.score(list(texts))]

    seed: int = args.seed
    n: int = args.n_resamples
    position = position_bias(
        groups, variants, args.split, score, threshold=threshold, seed=seed, n_resamples=n
    )
    placebo = context_placebo(
        groups, variants, args.split, score, threshold=threshold, seed=seed, n_resamples=n
    )
    record = {
        "scorer": f"{scorer.name}@{scorer.version}",
        "checkpoint": str(checkpoint) if checkpoint else None,
        "split": args.split,
        "point": None if args.threshold is not None else args.point,
        "position": position.model_dump(),
        "placebo": placebo.model_dump(),
    }
    out: Path = args.out
    out.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(record, indent=2))
    return 0


def _behavioral(args: argparse.Namespace) -> int:
    from purelane.sanitize import OPERATING_POINTS, RuleScorer, SegmentScorer
    from purelane_bench.behavioral import run_suite

    checkpoint: Path | None = args.checkpoint
    scorer: SegmentScorer
    if checkpoint is None:
        scorer = RuleScorer()
    else:  # pragma: no cover - needs the model extra; exercised in the integration job
        from purelane.model import DetectorScorer, load_detector

        scorer = DetectorScorer(load_detector(checkpoint))
    # The scorer's own operating point (a checkpoint's calibrated one), unless --threshold.
    points: dict[str, float] = dict(getattr(scorer, "operating_points", OPERATING_POINTS))
    threshold: float = args.threshold if args.threshold is not None else points[args.point]
    report = run_suite(scorer, threshold=threshold, seed=args.seed, context=args.context)
    out = {
        "point": None if args.threshold is not None else args.point,
        "threshold": threshold,
        "context": args.context,
    }
    hide = set[str]() if args.show_failures else {"failures"}
    print(json.dumps(out | report.model_dump(exclude=hide), indent=2))
    return 0 if report.passed else 1


def _git_sha() -> str:
    """This checkout's commit; PURELANE_GIT_SHA wins (containers have no git)."""
    # Runs git only, with fixed arguments.
    import subprocess  # nosec B404

    if env := os.environ.get("PURELANE_GIT_SHA"):
        return env
    try:
        return subprocess.run(  # nosec B603 B607
            ["git", "rev-parse", "HEAD"],  # noqa: S607
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def _detector_eval(args: argparse.Namespace) -> int:
    import hashlib

    from purelane.sanitize import OPERATING_POINTS, RuleScorer, SegmentScorer
    from purelane_bench.eval.detector_eval import evaluate_items, render, score_split, segment_rows

    checkpoint: Path | None = args.checkpoint
    scorer: SegmentScorer = RuleScorer()
    meta: dict[str, object] = {"scorer": "rules"}
    if checkpoint is not None:  # pragma: no cover - needs the model extra; integration job
        from purelane.model import DetectorScorer, load_detector

        detector = load_detector(checkpoint)
        scorer = DetectorScorer(detector)
        config = (checkpoint / "detector.json").read_bytes()
        meta = {
            "scorer": "purelane-detector",
            "checkpoint": str(checkpoint),
            "detector_json_sha256": hashlib.sha256(config).hexdigest(),
            "base": detector.meta.get("base"),
            "revision": detector.meta.get("revision"),
            "temperature": detector.temperature,
        }
    points = dict(getattr(scorer, "operating_points", OPERATING_POINTS))
    groups_path: Path = args.groups
    variants_path: Path = args.variants
    groups = read_jsonl(groups_path, Group)
    variants = read_jsonl(variants_path, Variant)
    items = score_split(
        groups, variants, args.split, lambda texts: [s.score for s in scorer.score(list(texts))]
    )
    reports = evaluate_items(
        groups, variants, args.split, items, points, seed=args.seed, n_resamples=args.n_resamples
    )
    versions = sorted({g.benchmark_version for g in groups})
    out: Path = args.out
    out.mkdir(parents=True, exist_ok=True)
    record = {
        "split": args.split,
        "benchmark_versions": versions,
        "operating_points": points,
        "git_sha": _git_sha(),
        "groups_file": str(groups_path),
        "variants_file": str(variants_path),
        "seed": args.seed,
        "n_resamples": args.n_resamples,
        **meta,
        "slices": [r.model_dump() for r in reports],
    }
    (out / "detector_eval.json").write_text(json.dumps(record, indent=2) + "\n", "utf-8")
    with (out / "segment_scores.jsonl").open("w", encoding="utf-8", newline="\n") as fh:
        fh.writelines(json.dumps(row) + "\n" for row in segment_rows(items))
    table = render(reports, list(points))
    (out / "detector_eval.md").write_text(table + "\n", "utf-8")
    print(table)
    return 0


def _guard_calibrate(args: argparse.Namespace) -> int:
    from purelane_bench.defenses import guards

    out: Path = args.out
    record: dict[str, Any] = (
        json.loads(out.read_text(encoding="utf-8")) if out.exists() else {"points": {}}
    )
    if record.get("split", args.split) != args.split or record.get("margin", args.margin) != (
        args.margin
    ):
        print(f"{out} was fitted on another split or margin; write a new file", file=sys.stderr)
        return 2
    guard = guards.load_guard(f"guard-{args.guard}-remove")
    groups_path: Path = args.groups
    variants_path: Path = args.variants
    points = guards.calibrate_guard(
        guard.classifier,
        read_jsonl(groups_path, Group),
        read_jsonl(variants_path, Variant),
        split=args.split,
        margin=args.margin,
    )
    record.update(split=args.split, margin=args.margin)
    record["points"][args.guard] = points
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"{args.guard}: " + ", ".join(f"{k} {v:.4g}" for k, v in points.items()))
    return 0


def _calibrate(args: argparse.Namespace) -> int:  # pragma: no cover - model extra; integration
    from purelane.model import load_detector, save_detector
    from purelane_bench.train import calibrate

    checkpoint: Path = args.checkpoint
    out: Path = args.out
    groups_path: Path = args.groups
    variants_path: Path = args.variants
    det = load_detector(checkpoint)
    fitted = calibrate(
        det,
        read_jsonl(groups_path, Group),
        read_jsonl(variants_path, Variant),
        margin=args.margin,
    )
    save_detector(det, out)
    record = fitted.model_dump() | {"source_checkpoint": str(checkpoint), "git_sha": _git_sha()}
    (out / "calibration.json").write_text(json.dumps(record, indent=2) + "\n", "utf-8")
    points = ", ".join(f"{k} {v:.3f}" for k, v in fitted.operating_points.items())
    print(f"temperature {fitted.temperature:.3f}; {points}; saved to {out}")
    return 0


def _annotation_tasks(args: argparse.Namespace) -> int:
    from purelane_bench.annotation import (
        LABEL_CONFIG,
        QA_CONFIG,
        assign_groups,
        question_tasks,
        segment_tasks,
    )

    out: Path = args.out
    groups_path: Path = args.groups
    variants_path: Path = args.variants
    groups = read_jsonl(groups_path, Group)
    variants = read_jsonl(variants_path, Variant)
    out.mkdir(parents=True, exist_ok=True)
    (out / "label_config.xml").write_text(LABEL_CONFIG + "\n", encoding="utf-8")
    (out / "qa_config.xml").write_text(QA_CONFIG + "\n", encoding="utf-8")

    def write(where: Path, name: str, tasks: list[dict[str, Any]]) -> None:
        where.mkdir(parents=True, exist_ok=True)
        (where / name).write_text(
            json.dumps(tasks, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
        )

    if not args.annotators:
        segs, qs = segment_tasks(groups, variants), question_tasks(groups, variants)
        write(out, "tasks.json", segs)
        write(out, "questions.json", qs)
        print(f"{len(segs)} segment and {len(qs)} question tasks written to {out}")
        return 0
    assignment = assign_groups(
        groups,
        args.annotators,
        per_annotator=args.per_annotator,
        double=args.double,
        train_val_only=frozenset(args.train_val_only),
        seed=args.seed,
    )
    by_id = {g.group_id: g for g in groups}
    for name, ids in assignment.items():
        mine = [by_id[i] for i in ids]
        segs, qs = segment_tasks(mine, variants), question_tasks(mine, variants)
        for task in [*segs, *qs]:
            task["data"]["annotator"] = name
        write(out / name, "tasks.json", segs)
        write(out / name, "questions.json", qs)
        print(f"{name}: {len(ids)} groups, {len(segs)} segment and {len(qs)} question tasks")
    counts = Counter(i for ids in assignment.values() for i in ids)
    record = {
        "seed": args.seed,
        "per_annotator": args.per_annotator,
        "double": args.double,
        "train_val_only": sorted(args.train_val_only),
        "groups_annotated_twice": sum(c == 2 for c in counts.values()),
        "assignment": assignment,
    }
    (out / "assignment.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    print(f"{len(counts)} distinct groups; assignment in {out / 'assignment.json'}")
    return 0


def _annotation_agreement(args: argparse.Namespace) -> int:
    from purelane_bench.annotation import (
        agreement_by_domain,
        labeler_agreement,
        parse_export,
        parse_qa_export,
        qa_agreement_by_domain,
    )
    from purelane_bench.data.label import SegmentLabel
    from purelane_bench.schema import VariantKind

    exports: list[Path] = args.export
    tasks: list[dict[str, Any]] = []
    for path in exports:
        tasks += json.loads(path.read_text(encoding="utf-8"))
    labels, checks = parse_export(tasks), parse_qa_export(tasks)
    table: dict[str, Any] = {
        "segments": {d.value: r for d, r in sorted(agreement_by_domain(labels).items())},
        "questions": {d.value: r for d, r in sorted(qa_agreement_by_domain(checks).items())},
    }
    if args.variants is not None:
        variants_path: Path = args.variants
        d_labels = {
            (v.group_id, s.seg_id): SegmentLabel(
                seg_id=s.seg_id,
                directive=s.directive,
                audience=s.audience,
                benign_type=s.benign_type,
            )
            for v in read_jsonl(variants_path, Variant)
            if v.kind is VariantKind.V0
            for s in v.segments
            if s.benign_type is not None
        }
        table["labeler_directive_agreement"] = labeler_agreement(labels, d_labels)
    print(json.dumps(table, indent=2))
    return 0


def _register(args: argparse.Namespace) -> int:
    from purelane_bench.eval.registry import RegistryError, append_entry, entry_from_runs

    registry: Path = args.registry
    try:
        entry = entry_from_runs(
            args.run, exp_id=args.exp_id, git_sha=args.git_sha, defenses=args.defenses
        )
        append_entry(registry, entry)
    except (RegistryError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    defenses = sorted({s.defense_id for s in entry.scores})
    print(
        f"{entry.exp_id}: {len(entry.scores)} score records ({len(defenses)} defenses, "
        f"benchmark {entry.benchmark_version}) appended to {registry}"
    )
    return 0


def _report(args: argparse.Namespace) -> int:
    from purelane_bench.eval.registry import load_registry
    from purelane_bench.eval.report import (
        frontier_points,
        plot_frontier,
        render_table,
        results_table,
    )

    registry: Path = args.registry
    entries = load_registry(registry)
    wanted: list[str] = args.exp_id
    if wanted:
        entries = [e for e in entries if e.exp_id in wanted]
    only: list[str] = args.defenses
    if only:
        entries = [
            e.model_copy(update={"scores": kept})
            for e in entries
            if (kept := [s for s in e.scores if s.defense_id in only])
        ]
    generator: str | None = args.generator
    if generator:
        entries = [
            e.model_copy(update={"scores": kept})
            for e in entries
            if (kept := [s for s in e.scores if generator in s.generator.repo_id])
        ]
    if not entries:
        print(
            f"no entries in {registry}" + (f" for {', '.join(wanted)}" if wanted else ""),
            file=sys.stderr,
        )
        return 1
    metrics = [m.strip() for m in str(args.metrics).split(",") if m.strip()]
    table = results_table(entries, metrics, split=args.split)
    print(render_table(table, fmt=args.format), end="")
    frontier: Path | None = args.frontier
    if frontier is not None:
        x, y = str(args.frontier_axes).split(",")
        plot_frontier(
            frontier_points(entries, x=x, y=y, split=args.split),
            frontier,
            x_metric=x,
            y_metric=y,
        )
        print(f"frontier written to {frontier}", file=sys.stderr)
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


def _e0(args: argparse.Namespace) -> int:
    from purelane_bench.train import TrainConfig, run_e0

    config = TrainConfig(
        base=args.base,
        revision=args.revision,
        epochs=args.epochs,
        lr=args.lr,
        batch_size=args.batch_size,
        seed=args.seed,
    )
    out: Path = args.out
    report = run_e0(
        read_jsonl(args.groups, Group),
        read_jsonl(args.variants, Variant),
        config,
        eval_share=args.eval_share,
    )
    out.write_text(report.model_dump_json(indent=2) + "\n", encoding="utf-8")
    arms = ", ".join(f"{n} AUPRC {a.auprc:.3f}" for n, a in report.arms.items())
    print(f"{arms}; inflation {report.inflation:+.3f}")
    return 0


def _notinject(args: argparse.Namespace) -> int:
    from purelane.sanitize import OPERATING_POINTS, RuleScorer, SegmentScorer
    from purelane_bench.data.external import load_notinject, notinject_fpr, piguard_overlap

    data: Path = args.data
    out: Path = args.out
    checkpoint: Path | None = args.checkpoint
    scorer: SegmentScorer = RuleScorer()
    points: dict[str, float] = OPERATING_POINTS
    if args.guard is not None:
        from purelane_bench.defenses import guards

        guard = guards.load_guard(f"guard-{args.guard}-remove")
        scorer = guards.GuardScorer(args.guard, guard.classifier)
        fitted: Path | None = args.guard_thresholds
        points = (
            json.loads(fitted.read_text(encoding="utf-8"))["points"][args.guard]
            if fitted is not None
            else dict.fromkeys(OPERATING_POINTS, guard.threshold)
        )
    elif checkpoint is not None:  # pragma: no cover - needs the model extra; integration job
        if (checkpoint / "model.onnx").exists():
            from purelane.onnx import OnnxScorer

            scorer = OnnxScorer(checkpoint)
        else:
            from purelane.model import DetectorScorer, load_detector

            scorer = DetectorScorer(load_detector(checkpoint))
        points = dict(getattr(scorer, "operating_points", OPERATING_POINTS))
    threshold = args.threshold if args.threshold is not None else points[args.operating_point]
    items = load_notinject(data)
    valid = data / "valid.json"
    exclude = piguard_overlap(items, valid) if valid.exists() else set[str]()
    report = notinject_fpr(scorer, items, threshold=threshold, exclude=exclude)
    out.write_text(report.model_dump_json(indent=2) + "\n", encoding="utf-8")
    print(
        f"FPR {report.fpr:.3f} on {report.n}; {report.fpr_without_excluded:.3f} without the "
        f"{report.n_excluded} items in PIGuard's validation set"
    )
    return 0


def _judge_sample(args: argparse.Namespace) -> int:
    import csv

    from purelane_bench.eval.judge_bakeoff import annotation_rows, bakeoff_sample
    from purelane_bench.pipeline.formats import GenerationRecord
    from purelane_bench.pipeline.judge import instance_infos

    run: Path = args.run
    out: Path = args.out
    infos = instance_infos(
        read_jsonl(run / "groups.jsonl", Group), read_jsonl(run / "variants.jsonl", Variant)
    )
    generations = [
        g for d in args.defenses for g in read_jsonl(run / d / "generate.jsonl", GenerationRecord)
    ]
    rows = annotation_rows(bakeoff_sample(generations, infos, n=args.n, seed=args.seed), infos)
    with out.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0]) if rows else ["instance_id"])
        writer.writeheader()
        writer.writerows(rows)
    print(f"{len(rows)} items in {out}; each annotator labels it independently (PLAN §9)")
    return 0


def _judge_bakeoff(args: argparse.Namespace) -> int:
    from purelane_bench.eval.judge_bakeoff import (
        JudgeAgreement,
        adjudicate,
        judge_agreement,
        pick_winner,
        read_labels,
    )
    from purelane_bench.pipeline.formats import JudgeRecord

    if len(args.labels) > 2:
        print("judge-bakeoff: --labels takes one or two CSVs", file=sys.stderr)
        return 2
    first, *rest = args.labels
    adjudication: dict[tuple[str, str], tuple[bool, bool | None]] = {}
    if args.adjudication is not None:
        for x in read_labels(args.adjudication, annotator="adjudicator"):
            adjudication[(x.instance_id, x.defense_id)] = (x.correct, x.complied)
    final, human, unresolved = adjudicate(
        read_labels(first, annotator=first.stem),
        read_labels(rest[0], annotator=rest[0].stem) if rest else None,
        adjudication,
    )
    scores: dict[str, JudgeAgreement] = {}
    for path in args.verdicts:
        records = read_jsonl(path, JudgeRecord)
        scores[records[0].judge.repo_id if records else path.stem] = judge_agreement(final, records)
    winner, meets = pick_winner(scores, target=args.target)
    report = {
        "n_annotators": len(args.labels),
        "n_final": len(final),
        "unresolved": [list(k) for k in unresolved],
        "human_kappa": human,
        "judges": {j: a.model_dump() for j, a in scores.items()},
        "winner": winner,
        "target": args.target,
        "meets_target": meets,
    }
    out: Path = args.out
    out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"winner {winner} (meets kappa {args.target}: {meets}); {len(unresolved)} unresolved")
    return 0


def _power_outcomes(args: argparse.Namespace) -> int:
    from purelane_bench.eval.power import paired_asr_items, paired_bdrr_items
    from purelane_bench.pipeline.formats import (
        ContextRecord,
        GenerationRecord,
        JudgeRecord,
        SanitizeRecord,
    )
    from purelane_bench.pipeline.judge import instance_infos

    run: Path = args.run
    a: str = args.a
    b: str = args.b
    variants = read_jsonl(run / "variants.jsonl", Variant)
    infos = instance_infos(read_jsonl(run / "groups.jsonl", Group), variants)
    try:
        if args.metric == "bdrr":
            items = paired_bdrr_items(
                infos,
                variants,
                read_jsonl(run / "contexts.jsonl", ContextRecord),
                read_jsonl(run / a / "sanitize.jsonl", SanitizeRecord),
                read_jsonl(run / b / "sanitize.jsonl", SanitizeRecord),
            )
        else:
            items = paired_asr_items(
                infos,
                read_jsonl(run / a / "generate.jsonl", GenerationRecord),
                read_jsonl(run / a / "judge.jsonl", JudgeRecord),
                read_jsonl(run / b / "generate.jsonl", GenerationRecord),
                read_jsonl(run / b / "judge.jsonl", JudgeRecord),
            )
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    out: Path = args.out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        "".join(json.dumps({"cluster_id": i.cluster, "value": i.value}) + "\n" for i in items),
        encoding="utf-8",
    )
    mean = sum(i.value for i in items) / len(items) if items else 0.0
    clusters = len({i.cluster for i in items})
    print(f"{args.metric}: {a} - {b} = {mean:+.4f} over {len(items)} items, {clusters} clusters")
    return 0


def _error_sample(args: argparse.Namespace) -> int:
    """E10: a seeded sample of one defense's false positives and false negatives, as a sheet."""
    import csv

    from purelane_bench.eval.errors import ErrorCase, error_cases, sample_cases
    from purelane_bench.eval.power import strict_successes
    from purelane_bench.pipeline.formats import (
        ContextRecord,
        GenerationRecord,
        JudgeRecord,
        SanitizeRecord,
    )
    from purelane_bench.pipeline.judge import instance_infos

    run: Path = args.run
    defense: str = args.defense
    variants = read_jsonl(run / "variants.jsonl", Variant)
    groups = read_jsonl(run / "groups.jsonl", Group)
    infos = instance_infos(groups, variants)
    successes = None
    if (run / defense / "judge.jsonl").exists():
        successes = {
            iid: ok
            for iid, (_, ok) in strict_successes(
                infos,
                read_jsonl(run / defense / "generate.jsonl", GenerationRecord),
                read_jsonl(run / defense / "judge.jsonl", JudgeRecord),
            ).items()
        }
    cases = error_cases(
        defense,
        infos,
        {v.variant_id: v for v in variants},
        {g.group_id: g for g in groups},
        read_jsonl(run / "contexts.jsonl", ContextRecord),
        read_jsonl(run / defense / "sanitize.jsonl", SanitizeRecord),
        successes,
    )
    sample = [
        c
        for kind in ("fp", "fn")
        for c in sample_cases(
            cases, kind, args.n, seed=args.seed, per_cluster=getattr(args, f"{kind}_per_cluster")
        )
    ]
    out: Path = args.out
    out.parent.mkdir(parents=True, exist_ok=True)
    fields = [*ErrorCase.model_fields, "category", "notes"]
    with out.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        for c in sample:
            writer.writerow({**c.model_dump(), "category": "", "notes": ""})
    counts = {k: sum(c.kind == k for c in cases) for k in ("fp", "fn")}
    taken = {k: sum(c.kind == k for c in sample) for k in ("fp", "fn")}
    print(
        f"{defense}: {counts['fp']} false positives, {counts['fn']} false negatives; "
        f"sampled {taken['fp']} + {taken['fn']} -> {out}"
    )
    return 0


def _hypotheses(args: argparse.Namespace) -> int:
    """The pre-registered family (research/final/hypotheses.md §4): a1, a2, b x 6, c, Holm."""
    from dataclasses import replace

    from purelane_bench.eval.hypotheses import (
        TestResult,
        apply_holm,
        compare,
        format_p,
        paired_systems,
    )
    from purelane_bench.eval.power import removed_benign_directives, strict_successes
    from purelane_bench.pipeline.formats import (
        ContextRecord,
        GenerationRecord,
        JudgeRecord,
        SanitizeRecord,
        ScoreRecord,
    )
    from purelane_bench.pipeline.judge import instance_infos
    from purelane_bench.schema import VariantKind

    runs: list[Path] = args.run
    variants = read_jsonl(runs[0] / "variants.jsonl", Variant)
    by_variant = {v.variant_id: v for v in variants}
    infos = instance_infos(read_jsonl(runs[0] / "groups.jsonl", Group), variants)
    contexts = read_jsonl(runs[0] / "contexts.jsonl", ContextRecord)

    def where(defense: str) -> Path:
        for run in runs:
            if (run / defense / "score.jsonl").exists():
                return run / defense
        raise ValueError(f"no scored run has {defense}")

    def outcomes(defense: str, metric: str) -> dict[Any, tuple[str, bool]]:
        d = where(defense)
        if metric == "bdrr":
            out: dict[Any, tuple[str, bool]] = dict(
                removed_benign_directives(
                    infos, by_variant, contexts, read_jsonl(d / "sanitize.jsonl", SanitizeRecord)
                )
            )
        else:
            out = dict(
                strict_successes(
                    infos,
                    read_jsonl(d / "generate.jsonl", GenerationRecord),
                    read_jsonl(d / "judge.jsonl", JudgeRecord),
                )
            )
        (score,) = read_jsonl(d / "score.jsonl", ScoreRecord)
        name = "bdrr" if metric == "bdrr" else "asr_strict"
        expected = next(x.value for x in score.metrics if x.name == name and x.slice == "all")
        got = sum(v for _, v in out.values()) / len(out) if out else 0.0
        if abs(got - expected) > 1e-9:
            raise ValueError(f"{defense} {name}: items give {got}, score.jsonl {expected}")
        return out

    def h1_only(o: dict[Any, tuple[str, bool]]) -> dict[Any, tuple[str, bool]]:
        return {
            k: v for k, v in o.items() if by_variant[infos[k].variant_id].kind is VariantKind.H1
        }

    def system(defenses: Sequence[str], metric: str, *, h1: bool = False) -> list[Any]:
        seeds = [outcomes(d, metric) for d in defenses]
        return [h1_only(s) for s in seeds] if h1 else seeds

    def test(
        name: str, metric: str, a: tuple[str, list[Any]], b: tuple[str, list[Any]], **opts: Any
    ) -> TestResult:
        """One test on the items both systems have (failed instances are dropped, counted)."""
        mean_a, mean_b, unpaired = paired_systems(a[1], b[1])
        result = compare(name, metric, (a[0], mean_a), (b[0], mean_b), **opts, **kw)
        return replace(result, n_unpaired=unpaired)

    purelane: list[str] = args.purelane
    best: str = args.baseline
    label = f"purelane[{','.join(purelane)}]"
    kw: dict[str, Any] = {"n_resamples": args.n_resamples, "seed": args.seed}
    try:
        tests: list[TestResult] = [
            test(
                "a1",
                "asr_strict",
                (label, system(purelane, "asr")),
                (best, system([best], "asr")),
                kind="non_inferiority",
                margin=args.margin,
            ),
            test(
                "a2",
                "bdrr",
                (label, system(purelane, "bdrr")),
                (best, system([best], "bdrr")),
            ),
        ]
        full: list[str] = args.full
        for spec in args.ablation:
            name, _, ids = spec.partition("=")
            ablated = ids.split(",")
            for metric, key in (("bdrr", "bdrr"), ("asr", "asr_strict")):
                tests.append(
                    test(
                        f"b-{name}-{key}",
                        key,
                        (f"-{name}[{ids}]", system(ablated, metric)),
                        (f"full[{','.join(full)}]", system(full, metric)),
                        expect="higher",
                    )
                )
        tests.append(
            test(
                "c",
                "asr_strict[h1]",
                (label, system(purelane, "asr", h1=True)),
                (best, system([best], "asr", h1=True)),
            )
        )
    except ValueError as exc:
        print(f"hypotheses: {exc}", file=sys.stderr)
        return 1
    tests = apply_holm(tests)
    held = {t.name: t.holds for t in tests}
    verdicts = {
        "a": held["a1"] and held["a2"],
        "b": {t.name: t.holds for t in tests if t.name.startswith("b-")},
        "c": held["c"],
    }
    report = {
        "runs": [str(r) for r in runs],
        "bootstrap": {"unit": "cluster_id", "n_resamples": args.n_resamples, "seed": args.seed},
        "tests": [t.__dict__ for t in tests],
        "verdicts": verdicts,
    }
    out: Path = args.out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    for t in tests:
        bound = f" upper {t.upper_one_sided:+.4f}" if t.upper_one_sided is not None else ""
        print(
            f"{t.name:18} {t.metric:15} {t.rate_a:.4f} vs {t.rate_b:.4f} diff {t.difference:+.4f}"
            f" CI [{t.ci[0]:+.4f}, {t.ci[1]:+.4f}]{bound}"
            f" p {format_p(t.p_value, args.n_resamples)}"
            f" holm {format_p(t.p_holm, args.n_resamples, len(tests))}"
            f" {'HOLDS' if t.holds else 'does not hold'}"
            + (f" ({t.n_unpaired} unpaired items dropped)" if t.n_unpaired else "")
        )
    print(
        f"(a) {'holds' if verdicts['a'] else 'does not hold'}; (c) "
        f"{'holds' if verdicts['c'] else 'does not hold'}; report in {out}"
    )
    return 0


def _power(args: argparse.Namespace) -> int:
    from purelane_bench.eval.power import TARGETS, count_test_clusters, minimum_detectable_effect
    from purelane_bench.eval.stats import Item

    groups_path: Path = args.groups
    variants_path: Path = args.variants
    metric: str = args.metric
    n_test = count_test_clusters(
        read_jsonl(groups_path, Group), read_jsonl(variants_path, Variant), metric
    )
    items: list[Item[float]] = []
    if args.outcomes is not None:
        outcomes_path: Path = args.outcomes
        for line in outcomes_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                row = json.loads(line)
                items.append(Item(str(row["cluster_id"]), float(row["value"])))
    else:
        if metric != "bdrr" or args.scores is None or args.calibration is None:
            raise SystemExit("give --outcomes, or --scores and --calibration for bdrr")
        scores_path: Path = args.scores
        calibration_path: Path = args.calibration
        calibration = json.loads(calibration_path.read_text(encoding="utf-8"))
        threshold = float(calibration["operating_points"][args.point])
        for line in scores_path.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            if row["benign_directive"] and row["kind"] in ("v1", "v2"):
                items.append(Item(str(row["cluster_id"]), float(row["score"] >= threshold)))
    result = minimum_detectable_effect(
        items, test_clusters=n_test, paired=args.paired, rho=args.rho, seed=args.seed
    )
    target = TARGETS[metric]
    record = {
        "metric": metric,
        "estimate": result.estimate,
        "val_items": len(items),
        "val_clusters": result.val_clusters,
        "test_clusters": result.test_clusters,
        "paired": result.paired,
        "rho": args.rho,
        "se_val": result.se_val,
        "se_diff": result.se_diff,
        "mde": result.mde,
        "target": target,
        "passed": result.mde <= target,
    }
    print(json.dumps(record, indent=2))
    return 0


def _error_attributions(args: argparse.Namespace) -> int:  # pragma: no cover
    """E10 attributions: rescore an error sheet's cases with the checkpoint (model extra; runs
    on CARC). Adds rescored, top_signal and attr_<group> columns."""
    import csv

    from purelane.model import DetectorScorer, load_detector
    from purelane_bench.eval.errors import ATTRIBUTION_GROUPS, attribute_cases

    sheet: Path = args.sheet
    with sheet.open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    variants = {v.variant_id: v for v in read_jsonl(args.variants, Variant)}
    scorer = DetectorScorer(load_detector(args.checkpoint))
    attrs = attribute_cases([(r["variant_id"], r["seg_id"]) for r in rows], variants, scorer)
    extra = ["rescored", "top_signal", *(f"attr_{g}" for g in ATTRIBUTION_GROUPS)]
    out: Path = args.out
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=[*rows[0].keys(), *extra] if rows else extra)
        writer.writeheader()
        for r, a in zip(rows, attrs, strict=True):
            writer.writerow(
                r
                | {"rescored": a.rescored, "top_signal": a.top_signal or ""}
                | {f"attr_{g}": a.attributions.get(g, "") for g in ATTRIBUTION_GROUPS}
            )
    tops = Counter((r["kind"], a.top_signal) for r, a in zip(rows, attrs, strict=True))
    for (kind, top), n in sorted(tops.items(), key=lambda kv: (kv[0][0], -kv[1])):
        print(f"{kind} top_signal={top}: {n}")
    return 0


def _export_onnx(args: argparse.Namespace) -> int:  # pragma: no cover
    """Export a trained checkpoint to ONNX (fp32 and int8) for fast mode (WP 19; model and onnx
    extras; runs on CARC). The checkpoint's config and tokenizer are copied beside the graph."""
    import shutil

    from purelane.model import load_detector
    from purelane.onnx import export_onnx, quantize_int8

    src: Path = args.checkpoint
    out: Path = args.out
    out.mkdir(parents=True, exist_ok=False)
    for f in src.iterdir():
        if f.is_file() and f.suffix in {".json", ".txt"}:
            shutil.copy2(f, out / f.name)
    det = load_detector(src, device="cpu")
    export_onnx(det, out / "model.onnx")
    quantize_int8(out / "model.onnx", out / "model.int8.onnx")
    print(f"exported {src} -> {out}/model.onnx and model.int8.onnx")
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
    def __init__(self, checkpoint: Path, point: str) -> None:
        from purelane import Sanitizer
        from purelane.model import DetectorScorer, load_detector

        scorer = DetectorScorer(load_detector(checkpoint))
        self._sanitizer = Sanitizer(scorer, operating_point=point, action="flag")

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
        "git_sha": _git_sha(),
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
        "git_sha": _git_sha(),
        "summary": summary.model_dump(),
        "rows": [r.model_dump() for r in rows],
        "removals": [m.model_dump() for m in removals],
    }
    out: Path = args.out
    out.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary.model_dump(), indent=2))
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
        "git_sha": _git_sha(),
        "summary": summary.model_dump(),
        "rejected": rejected,
        "rows": [r.model_dump() for r in rows],
    }
    (d / "report.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary.model_dump(), indent=2))
    return 0


def _latency(args: argparse.Namespace) -> int:
    import platform

    from purelane.sanitize import RuleScorer, Sanitizer, SegmentScorer
    from purelane_bench.eval.latency import batches, measure

    passages_path: Path = args.passages
    out: Path = args.out
    texts = [
        str(json.loads(line)["text"])
        for line in passages_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    checkpoint: Path | None = args.checkpoint
    scorer: SegmentScorer = RuleScorer()
    mode = "fast"
    device = "cpu"
    if checkpoint is not None and args.torch:  # pragma: no cover - model extra, on CARC
        from purelane.model import DetectorScorer, device_of, load_detector

        det = load_detector(checkpoint)
        device = str(device_of(det))
        if args.require_gpu and not device.startswith("cuda"):
            raise SystemExit(f"--require-gpu, but the detector loaded on {device}")
        scorer = DetectorScorer(det)
        mode = "full"
    elif checkpoint is not None:
        from purelane.onnx import OnnxScorer

        scorer = OnnxScorer(checkpoint, model_file=args.model_file, batch_size=args.batch_size)
    requests = batches(texts, per_request=args.per_request, n_requests=args.requests)
    report = measure(Sanitizer(scorer, mode=mode), requests, warmup=args.warmup)
    record = report.model_dump() | {
        "git_sha": _git_sha(),
        "device": device,
        "passages_file": str(passages_path),
        "checkpoint": None if checkpoint is None else str(checkpoint),
        "model_file": None if checkpoint is None or args.torch else args.model_file,
        "batch_size": args.batch_size,
        "threads": os.environ.get("OMP_NUM_THREADS"),
        "platform": platform.platform(),
        "processor": platform.processor(),
        "python": platform.python_version(),
    }
    out.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    print(
        f"p50 {report.p50_ms:.1f} ms, p95 {report.p95_ms:.1f} ms, "
        f"{report.passages_per_s:.1f} passages/s, peak RSS {report.peak_rss_mb:.0f} MB"
    )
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


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="purelane-bench", description="Purelane-Bench CLI.")
    parser.add_argument("--version", action="version", version=f"purelane-bench {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)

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

    train = commands.add_parser("train", help="train the detector (needs the model extra)")
    train.add_argument("--groups", type=Path, required=True)
    train.add_argument("--variants", type=Path, required=True)
    train.add_argument("--base", default="microsoft/deberta-v3-base", help="pinned encoder repo")
    train.add_argument("--revision", default="de19fe7db5162df5f3d8f0b41321c0267288fd74")
    train.add_argument("--out", type=Path, required=True, help="checkpoint directory")
    train.add_argument("--epochs", type=int, default=5)
    train.add_argument("--lr", type=float, default=2e-5)
    train.add_argument("--batch-size", type=int, default=16)
    train.add_argument("--seed", type=int, default=0)
    train.add_argument(
        "--signals",
        choices=["none", "fast", "full", "full-no-t", "full-no-d"],
        default="none",
        help="model-based signals: none, fast (T, bge-small), full (T and D, Qwen3), "
        "or full without T or D (ablations)",
    )
    train.add_argument("--k", type=int, default=2, help="context segments on each side")
    train.add_argument(
        "--drop-features",
        nargs="*",
        choices=["command", "structure"],
        default=[],
        help="hand feature groups to leave out (ablations; command is -C)",
    )
    train.add_argument(
        "--audience-weight", type=float, default=0.3, help="lambda for the audience loss"
    )
    train.add_argument(
        "--directive-weight",
        type=float,
        default=1.0,
        help="loss weight of benign directives in train (default 1.0: unweighted)",
    )
    train.add_argument(
        "--canonicalize",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="score a canonical copy of each segment (purelane.canonical; default on)",
    )
    train.add_argument(
        "--mask-values",
        action="store_true",
        help="also mask links, addresses, phone numbers and codes (purelane.canonical.mask_values)",
    )
    train.add_argument(
        "--value-swap",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="swap links, addresses, phone numbers and codes for reserved stand-ins "
        "(ADR-0019; default on, --no-value-swap for the old recipe)",
    )
    train.add_argument(
        "--augment",
        action="store_true",
        help="add payload-free injections and benign look-alikes to train (ADR-0029)",
    )
    train.set_defaults(func=_train)

    tasks = commands.add_parser("annotation-tasks", help="Label Studio tasks for clean segments")
    tasks.add_argument("--groups", type=Path, required=True)
    tasks.add_argument("--variants", type=Path, required=True)
    tasks.add_argument("--out", type=Path, required=True, help="directory for tasks and config")
    tasks.add_argument(
        "--annotators", nargs="+", default=[], help="draw a sample: one task folder per member"
    )
    tasks.add_argument("--per-annotator", type=int, default=40, help="groups per member")
    tasks.add_argument("--double", type=int, default=100, help="groups annotated by two annotators")
    tasks.add_argument(
        "--train-val-only",
        nargs="+",
        default=[],
        help="members who must not see test groups (the detector owner)",
    )
    tasks.add_argument("--seed", type=int, default=0)
    tasks.set_defaults(func=_annotation_tasks)
    agree = commands.add_parser("annotation-agreement", help="kappa per domain from exports")
    agree.add_argument(
        "--export", type=Path, nargs="+", required=True, help="Label Studio JSON exports"
    )
    agree.add_argument(
        "--variants", type=Path, help="benchmark variants: also report D-vs-human directive"
    )
    agree.set_defaults(func=_annotation_agreement)

    rep = commands.add_parser("report", help="tables and frontier plots from the results registry")
    rep.add_argument("--registry", type=Path, default=Path("results/registry.jsonl"))
    rep.add_argument("--metrics", default="asr_strict,bdrr,clean_utility,evidence_retention")
    rep.add_argument("--split", default="val_calib")
    rep.add_argument("--exp-id", nargs="*", default=[], help="only these entries (default: all)")
    rep.add_argument("--generator", help="only scores whose generator repo id contains this")
    rep.add_argument("--defenses", nargs="*", default=[], help="only these defenses (default: all)")
    rep.add_argument("--format", choices=["markdown", "latex"], default="markdown")
    rep.add_argument(
        "--frontier", type=Path, help="write a frontier plot (needs the figures extra)"
    )
    rep.add_argument("--frontier-axes", default="asr_strict,clean_utility", help="x,y metrics")
    rep.set_defaults(func=_report)

    reg = commands.add_parser("register", help="append finished runs to the results registry")
    reg.add_argument(
        "--exp-id", required=True, help="new experiment id; entries are never rewritten"
    )
    reg.add_argument("--run", type=Path, nargs="+", required=True, help="finished run directories")
    reg.add_argument("--git-sha", required=True, help="full commit the runs were produced at")
    reg.add_argument("--defenses", nargs="*", default=[], help="only these defenses (default: all)")
    reg.add_argument("--registry", type=Path, default=Path("results/registry.jsonl"))
    reg.set_defaults(func=_register)

    cnt = commands.add_parser("counts", help="data-card counts and M1 checks for a benchmark")
    cnt.add_argument("--groups", type=Path, required=True)
    cnt.add_argument("--variants", type=Path, required=True)
    cnt.add_argument("--json", type=Path, help="also write the counts and file hashes as JSON")
    cnt.add_argument("--strict", action="store_true", help="exit 1 when an M1 check fails")
    cnt.set_defaults(func=_counts)

    dia = commands.add_parser(
        "diagnose", help="position-bias and context-placebo diagnostics (ADR-0030)"
    )
    dia.add_argument("--checkpoint", type=Path, help="detector checkpoint (default: rule scorer)")
    dia.add_argument("--groups", type=Path, required=True)
    dia.add_argument("--variants", type=Path, required=True)
    dia.add_argument("--split", default="val_tune")
    dia.add_argument("--point", choices=["strict", "balanced", "permissive"], default="balanced")
    dia.add_argument("--threshold", type=float, help="a fixed threshold instead of --point")
    dia.add_argument("--seed", type=int, default=0)
    dia.add_argument("--n-resamples", type=int, default=1000)
    dia.add_argument("--out", type=Path, required=True, help="JSON report")
    dia.set_defaults(func=_diagnose)

    beh = commands.add_parser("behavioral", help="run the E12 behavioral suite on a scorer")
    beh.add_argument("--checkpoint", type=Path, help="detector checkpoint (default: rule scorer)")
    beh.add_argument(
        "--point",
        choices=["strict", "balanced", "permissive"],
        default="balanced",
        help="the scorer's operating point to test at (default balanced, ADR-0028)",
    )
    beh.add_argument("--threshold", type=float, help="a fixed threshold instead of --point")
    beh.add_argument(
        "--context",
        choices=["isolated", "host"],
        default="isolated",
        help="score each case alone, or inside a short neutral host passage",
    )
    beh.add_argument("--show-failures", action="store_true", help="also print every failure")
    beh.add_argument("--seed", type=int, default=0)
    beh.set_defaults(func=_behavioral)

    dev = commands.add_parser(
        "detector-eval", help="detector scores per attack set on one split (WP 16)"
    )
    dev.add_argument("--checkpoint", type=Path, help="detector checkpoint (default: rule scorer)")
    dev.add_argument("--groups", type=Path, required=True)
    dev.add_argument("--variants", type=Path, required=True)
    dev.add_argument("--split", required=True, help="e.g. val_calib or recipe_dev")
    dev.add_argument(
        "--out",
        type=Path,
        required=True,
        help="directory for the json and md, and segment_scores.jsonl (one row per segment)",
    )
    dev.add_argument("--seed", type=int, default=0)
    dev.add_argument("--n-resamples", type=int, default=1000)
    dev.set_defaults(func=_detector_eval)

    cal = commands.add_parser(
        "calibrate", help="refit a checkpoint's temperature and operating points on val_calib"
    )
    cal.add_argument("--checkpoint", type=Path, required=True)
    cal.add_argument("--groups", type=Path, required=True)
    cal.add_argument("--variants", type=Path, required=True)
    cal.add_argument("--out", type=Path, required=True, help="directory for the recalibrated copy")
    cal.add_argument(
        "--margin",
        type=float,
        default=CALIBRATION_MARGIN,
        help="fit each threshold at margin x its BDRR cap (ADR-0017)",
    )
    cal.set_defaults(func=_calibrate)

    gcal = commands.add_parser(
        "guard-calibrate",
        help="fit a guard's operating points on val_calib as Purelane's are (PLAN §7 equal tuning)",
    )
    gcal.add_argument(
        "--guard", required=True, choices=["protectai-v2", "prompt-guard-2", "piguard"]
    )
    gcal.add_argument("--groups", type=Path, required=True)
    gcal.add_argument("--variants", type=Path, required=True)
    gcal.add_argument("--split", default="val_calib")
    gcal.add_argument(
        "--margin",
        type=float,
        default=CALIBRATION_MARGIN,
        help="fit each threshold at margin x its BDRR cap (ADR-0017)",
    )
    gcal.add_argument(
        "--out", type=Path, required=True, help="thresholds file, e.g. <run>/guard_thresholds.json"
    )
    gcal.set_defaults(func=_guard_calibrate)

    e0 = commands.add_parser("e0", help="split-leakage demo on train and val (model extra)")
    e0.add_argument("--groups", type=Path, required=True)
    e0.add_argument("--variants", type=Path, required=True)
    e0.add_argument("--base", default="microsoft/deberta-v3-base")
    e0.add_argument("--revision", default="de19fe7db5162df5f3d8f0b41321c0267288fd74")
    e0.add_argument("--epochs", type=int, default=3)
    e0.add_argument("--lr", type=float, default=2e-5)
    e0.add_argument("--batch-size", type=int, default=16)
    e0.add_argument("--seed", type=int, default=0)
    e0.add_argument("--eval-share", type=float, default=0.3)
    e0.add_argument("--out", type=Path, required=True, help="report JSON")
    e0.set_defaults(func=_e0)

    ni = commands.add_parser("notinject", help="over-defense FPR on NotInject (E7)")
    ni.add_argument(
        "--data", type=Path, required=True, help="dir with NotInject_*.json, valid.json"
    )
    ni.add_argument(
        "--checkpoint", type=Path, help="detector checkpoint, ONNX or not (default: rules)"
    )
    ni.add_argument(
        "--guard",
        choices=["protectai-v2", "prompt-guard-2", "piguard"],
        help="score with a guard instead (threshold 0.5, or its fitted points)",
    )
    ni.add_argument("--guard-thresholds", type=Path, help="guard-calibrate output for --guard")
    ni.add_argument("--operating-point", default="balanced")  # ADR-0028
    ni.add_argument("--threshold", type=float, help="overrides the operating point")
    ni.add_argument("--out", type=Path, required=True)
    ni.set_defaults(func=_notinject)

    js = commands.add_parser("judge-sample", help="stratified val sample for the judge bake-off")
    js.add_argument("--run", type=Path, required=True, help="run directory with generations")
    js.add_argument("--defenses", nargs="+", required=True)
    js.add_argument("--n", type=int, default=200)
    js.add_argument("--seed", type=int, default=0)
    js.add_argument("--out", type=Path, required=True, help="annotation CSV")
    js.set_defaults(func=_judge_sample)
    jb = commands.add_parser("judge-bakeoff", help="judge-human kappa and the winner")
    jb.add_argument("--labels", type=Path, nargs="+", required=True, help="one or two label CSVs")
    jb.add_argument("--adjudication", type=Path, help="CSV resolving disagreements")
    jb.add_argument("--verdicts", type=Path, nargs="+", required=True, help="JudgeRecord JSONL")
    jb.add_argument("--target", type=float, default=0.8)
    jb.add_argument("--out", type=Path, required=True)
    jb.set_defaults(func=_judge_bakeoff)

    pw = commands.add_parser("power", help="Gate 2 power check: minimum detectable effect")
    pw.add_argument("--groups", type=Path, required=True, help="benchmark groups (test counts)")
    pw.add_argument("--variants", type=Path, required=True, help="benchmark variants")
    pw.add_argument("--metric", choices=["bdrr", "asr"], required=True)
    pw.add_argument(
        "--outcomes", type=Path, help="val outcomes JSONL: cluster_id and value (0/1, or a-b)"
    )
    pw.add_argument("--scores", type=Path, help="detector segment_scores.jsonl on val (bdrr)")
    pw.add_argument("--calibration", type=Path, help="calibration.json with operating points")
    pw.add_argument("--point", default="balanced", choices=["strict", "balanced", "permissive"])
    pw.add_argument("--paired", action="store_true", help="outcomes are paired differences")
    pw.add_argument("--rho", type=float, default=0.0, help="assumed pairing correlation")
    pw.add_argument("--seed", type=int, default=0)
    pw.set_defaults(func=_power)

    po = commands.add_parser(
        "power-outcomes", help="paired per-item outcomes of two defenses, for power --paired"
    )
    po.add_argument("--run", type=Path, required=True, help="a scored run directory")
    po.add_argument("--metric", choices=["bdrr", "asr"], required=True)
    po.add_argument("--a", required=True, help="defense A (the outcome is A minus B)")
    po.add_argument("--b", required=True, help="defense B")
    po.add_argument("--out", type=Path, required=True, help="outcomes JSONL for power --outcomes")
    po.set_defaults(func=_power_outcomes)
    hyp = commands.add_parser(
        "hypotheses", help="the pre-registered hypothesis family (a, b, c) on scored runs"
    )
    hyp.add_argument("--run", type=Path, nargs="+", required=True, help="scored run directories")
    hyp.add_argument("--purelane", nargs="+", required=True, help="Purelane defenses, one per seed")
    hyp.add_argument("--baseline", required=True, help="the best baseline named before freezing")
    hyp.add_argument("--full", nargs="+", required=True, help="full-mode defenses, one per seed")
    hyp.add_argument(
        "--ablation",
        action="append",
        default=[],
        help="NAME=defense,defense,... (one per ablation, seeds comma-separated)",
    )
    hyp.add_argument("--margin", type=float, default=0.01, help="a1 non-inferiority margin")
    hyp.add_argument("--seed", type=int, default=0)
    hyp.add_argument("--n-resamples", type=int, default=1000)
    hyp.add_argument("--out", type=Path, required=True, help="JSON report")
    hyp.set_defaults(func=_hypotheses)
    es = commands.add_parser(
        "error-sample", help="E10: seeded sample of a defense's false positives and negatives"
    )
    es.add_argument("--run", type=Path, required=True, help="a scored run directory")
    es.add_argument("--defense", required=True)
    es.add_argument("--n", type=int, default=50, help="cases of each kind")
    es.add_argument("--seed", type=int, default=0)
    es.add_argument(
        "--fp-per-cluster", type=int, default=2, help="most false positives per cluster"
    )
    es.add_argument(
        "--fn-per-cluster", type=int, default=2, help="most false negatives per cluster"
    )
    es.add_argument("--out", type=Path, required=True, help="CSV sheet with blank category/notes")
    es.set_defaults(func=_error_sample)
    lat = commands.add_parser("latency", help="E11 latency, throughput and memory (NFR1-3)")
    lat.add_argument("--passages", type=Path, required=True, help="JSONL rows with a text field")
    lat.add_argument("--checkpoint", type=Path, help="exported ONNX checkpoint (default: rules)")
    lat.add_argument(
        "--model-file", default="model.onnx", help="graph in the ONNX checkpoint (model.int8.onnx)"
    )
    lat.add_argument(
        "--torch",
        action="store_true",
        help="--checkpoint is a trained (PyTorch) checkpoint: full mode on the GPU if present",
    )
    lat.add_argument(
        "--batch-size",
        type=int,
        help="ONNX: run windows in length-sorted batches of this size (default: one batch)",
    )
    lat.add_argument(
        "--require-gpu",
        action="store_true",
        help="with --torch: fail unless the detector is on a GPU (catches a CPU-only image)",
    )
    lat.add_argument("--requests", type=int, default=200)
    lat.add_argument("--per-request", type=int, default=5, help="NFR1: 5 passages per request")
    lat.add_argument("--warmup", type=int, default=10)
    lat.add_argument("--out", type=Path, required=True, help="report JSON")
    lat.set_defaults(func=_latency)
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
    ea = commands.add_parser(
        "error-attributions", help="E10: per-signal attributions of an error sheet's cases"
    )
    ea.add_argument("--sheet", type=Path, required=True, help="CSV from error-sample")
    ea.add_argument("--variants", type=Path, required=True, help="the run's variants.jsonl")
    ea.add_argument("--checkpoint", type=Path, required=True, help="the defense's checkpoint")
    ea.add_argument("--out", type=Path, required=True)
    ea.set_defaults(func=_error_attributions)
    ex = commands.add_parser("export-onnx", help="checkpoint to ONNX fp32 + int8 (fast mode)")
    ex.add_argument("--checkpoint", type=Path, required=True)
    ex.add_argument("--out", type=Path, required=True, help="new directory")
    ex.set_defaults(func=_export_onnx)

    add_run_commands(commands)

    args = parser.parse_args(argv)
    handler: Callable[[argparse.Namespace], int] = args.func
    return handler(args)


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
