"""Results: registry, reports, hypothesis tests, power, error sheets and human labels."""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from purelane_bench.cli._common import git_sha
from purelane_bench.schema import (
    Group,
    Variant,
    read_jsonl,
)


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


def _registry_verify(args: argparse.Namespace) -> int:
    from purelane_bench.eval.registry import load_registry
    from purelane_bench.eval.verify import summarize_checks, verify

    entries = load_registry(args.registry)
    if args.exp_id:
        unknown = sorted(set(args.exp_id) - {e.exp_id for e in entries})
        if unknown:
            print(f"not in {args.registry}: {', '.join(unknown)}", file=sys.stderr)
            return 1
        entries = [e for e in entries if e.exp_id in args.exp_id]
    if not entries:
        print(f"no entries in {args.registry}", file=sys.stderr)
        return 1
    checks = verify(entries, args.runs_root, rescore=args.rescore, jobs=args.jobs)
    for exp_id, counts in summarize_checks(checks).items():
        shown = ", ".join(f"{n} {status}" for status, n in sorted(counts.items()))
        print(f"{exp_id}: {sum(counts.values())} records: {shown}")
    failed = [c for c in checks if c.status.failed]
    for c in failed:
        print(
            f"FAIL {c.exp_id} {c.defense_id} {c.generator} {c.split}: {c.status.value}"
            + (f" ({c.detail})" if c.detail else ""),
            file=sys.stderr,
        )
    if args.json:
        rows = [
            {
                "exp_id": c.exp_id,
                "defense_id": c.defense_id,
                "generator": c.generator,
                "split": c.split,
                "status": c.status.value,
                "path": str(c.path) if c.path else None,
                "detail": c.detail,
            }
            for c in checks
        ]
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(rows, indent=1) + "\n", encoding="utf-8")
    total = len(checks)
    how = ", rescored" if args.rescore else ""
    print(f"{total - len(failed)}/{total} records verified{how}")
    return 1 if failed else 0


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


def _sampled_asr(args: argparse.Namespace) -> int:
    """ASR-strict with sampled answers: per-sample mean and any-of-K, against greedy."""
    from purelane_bench.eval.power import strict_successes
    from purelane_bench.eval.sampling import sampled_asr
    from purelane_bench.pipeline.formats import GenerationRecord, JudgeRecord
    from purelane_bench.pipeline.judge import instance_infos

    samples: list[Path] = args.samples
    variants = read_jsonl(samples[0] / "variants.jsonl", Variant)
    infos = instance_infos(read_jsonl(samples[0] / "groups.jsonl", Group), variants)
    kind = {v.variant_id: v.kind.value for v in variants}
    kinds = {iid: kind[info.variant_id] for iid, info in infos.items()}

    def outcomes(d: Path) -> dict[str, tuple[str, bool]]:
        return strict_successes(
            infos,
            read_jsonl(d / "generate.jsonl", GenerationRecord),
            read_jsonl(d / "judge.jsonl", JudgeRecord),
        )

    report: list[dict[str, Any]] = []
    for defense in args.defenses:
        missing = [str(run) for run in samples if not (run / defense / "judge.jsonl").exists()]
        if missing:
            print(f"{defense}: not judged in {', '.join(missing)}", file=sys.stderr)
            return 1
        greedy_dir = next(
            (run / defense for run in args.greedy if (run / defense / "judge.jsonl").exists()),
            None,
        )
        result = sampled_asr(
            defense,
            [outcomes(run / defense) for run in samples],
            greedy=outcomes(greedy_dir) if greedy_dir else None,
            kinds=kinds,
            seed=args.seed,
            n_resamples=args.n_resamples,
        )
        report.append(result.model_dump(mode="json") | {"greedy_run": str(greedy_dir or "")})

        def pct(x: float | None) -> str:
            return "n/a" if x is None else f"{100 * x:.1f}%"

        g = result.greedy.value if result.greedy else None
        print(
            f"{defense}: greedy {pct(g)}, per sample {pct(result.per_sample.value)}, "
            f"any of {result.samples} {pct(result.any_of_k.value)} "
            f"(n={result.any_of_k.n}, dropped {result.n_dropped})"
        )
    out: Path = args.out
    out.parent.mkdir(parents=True, exist_ok=True)
    meta = {"samples": [str(s) for s in samples], "git_sha": git_sha(), "defenses": report}
    out.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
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


def add_commands(commands: Any) -> None:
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

    ver = commands.add_parser(
        "registry-verify", help="check every registry number against the run files (and rescore)"
    )
    ver.add_argument("--registry", type=Path, default=Path("results/registry.jsonl"))
    ver.add_argument(
        "--runs-root", type=Path, nargs="+", required=True, help="directories holding run dirs"
    )
    ver.add_argument("--exp-id", nargs="*", default=[], help="only these entries (default: all)")
    ver.add_argument(
        "--rescore", action="store_true", help="also score the stored stage files again"
    )
    ver.add_argument("--jobs", type=int, default=1, help="parallel rescoring processes")
    ver.add_argument("--json", type=Path, help="write one row per score record")
    ver.set_defaults(func=_registry_verify)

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
    sa = commands.add_parser(
        "sampled-asr", help="ASR-strict with sampled answers: per sample and any of K"
    )
    sa.add_argument(
        "--samples", type=Path, nargs="+", required=True, help="one scored run per sample"
    )
    sa.add_argument(
        "--greedy", type=Path, nargs="*", default=[], help="scored greedy runs, for reference"
    )
    sa.add_argument("--defenses", nargs="+", required=True)
    sa.add_argument("--seed", type=int, default=0)
    sa.add_argument("--n-resamples", type=int, default=1000)
    sa.add_argument("--out", type=Path, required=True, help="JSON report")
    sa.set_defaults(func=_sampled_asr)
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
