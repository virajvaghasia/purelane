"""The detector: training, calibration, evaluation, export and latency."""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from purelane.calibration import CALIBRATION_MARGIN
from purelane_bench.cli._common import git_sha
from purelane_bench.schema import (
    Group,
    Variant,
    read_jsonl,
)


def _train(args: argparse.Namespace) -> int:
    if args.mask_values and args.value_swap:
        print("--mask-values is another recipe: add --no-value-swap", file=sys.stderr)
        return 2
    from purelane_bench.attacks.human import file_sha256
    from purelane_bench.attacks.v2train import PoolText, Rewrite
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
        augment_contacts=args.augment_contacts or args.pair_contacts,
        pair_contacts=args.pair_contacts,
        human=file_sha256(args.human) if args.human else None,
        rewrites=file_sha256(args.rewrites) if args.rewrites else None,
    )
    groups_path: Path = args.groups
    variants_path: Path = args.variants
    out: Path = args.out
    report = train_detector(
        read_jsonl(groups_path, Group),
        read_jsonl(variants_path, Variant),
        config,
        out,
        human_pool=read_jsonl(args.human, PoolText) if args.human else None,
        rewrites=read_jsonl(args.rewrites, Rewrite) if args.rewrites else None,
    )
    print(f"best epoch {report.best_epoch}; temperature {report.temperature:.3f}; saved to {out}")
    return 0


def _threshold_stability(args: argparse.Namespace) -> int:
    from purelane_bench.eval.thresholds import ScoreRow, stability

    rows = stability(
        read_jsonl(args.calib, ScoreRow),
        read_jsonl(args.tune, ScoreRow),
        margin=args.margin,
        n_resamples=args.n_resamples,
        seed=args.seed,
    )
    record = {
        "calib": str(args.calib),
        "tune": str(args.tune),
        "margin": args.margin,
        "n_resamples": args.n_resamples,
        "seed": args.seed,
        "git_sha": git_sha(),
        "points": [r.model_dump() for r in rows],
    }
    out: Path = args.out
    out.write_text(json.dumps(record, indent=2) + "\n", "utf-8")
    for r in rows:
        print(
            f"{r.point}: {r.threshold:.3g} [{r.ci_low:.3g}, {r.ci_high:.3g}]; benign val_tune "
            f"segments within x{2} of it {r.benign_near:.1%}, at or above {r.benign_above:.1%}"
        )
    return 0


def _diagnose(args: argparse.Namespace) -> int:
    from purelane.sanitize import OPERATING_POINTS, RuleScorer, SegmentScorer
    from purelane_bench.eval.diagnostics import casing, context_placebo, position_bias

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
        groups,
        variants,
        args.split,
        score,
        threshold=threshold,
        seed=seed,
        n_resamples=n,
        donor_domain=args.placebo_domain,
    )
    cased = casing(
        groups, variants, args.split, score, threshold=threshold, seed=seed, n_resamples=n
    )
    record = {
        "scorer": f"{scorer.name}@{scorer.version}",
        "checkpoint": str(checkpoint) if checkpoint else None,
        "split": args.split,
        "point": None if args.threshold is not None else args.point,
        "position": position.model_dump(),
        "placebo_domain": args.placebo_domain,
        "placebo": placebo.model_dump(),
        "casing": cased.model_dump(),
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
        "git_sha": git_sha(),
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


def _lexical_baseline(args: argparse.Namespace) -> int:
    from purelane_bench import lexical
    from purelane_bench.eval.detector_eval import evaluate_items, render, score_split, segment_rows

    groups = read_jsonl(args.groups, Group)
    variants = read_jsonl(args.variants, Variant)
    score, report = lexical.fit_baseline(
        groups, variants, lexical.sklearn_fit(args.seed), seed=args.seed, margin=args.margin
    )
    out: Path = args.out
    out.mkdir(parents=True, exist_ok=True)
    meta = {
        "git_sha": git_sha(),
        "groups_file": str(args.groups),
        "variants_file": str(args.variants),
        "benchmark_versions": sorted({g.benchmark_version for g in groups}),
    }
    (out / "report.json").write_text(
        json.dumps({**meta, **report.model_dump()}, indent=2) + "\n", "utf-8"
    )
    points = report.operating_points
    for split in args.splits:
        items = score_split(groups, variants, split, score)
        reports = evaluate_items(
            groups, variants, split, items, points, seed=args.seed, n_resamples=args.n_resamples
        )
        where = out / f"eval_{split}"
        where.mkdir(exist_ok=True)
        record = {
            "split": split,
            "scorer": lexical.RECIPE,
            "operating_points": points,
            "seed": args.seed,
            "n_resamples": args.n_resamples,
            **meta,
            "slices": [r.model_dump() for r in reports],
        }
        (where / "detector_eval.json").write_text(json.dumps(record, indent=2) + "\n", "utf-8")
        with (where / "segment_scores.jsonl").open("w", encoding="utf-8", newline="\n") as fh:
            fh.writelines(json.dumps(row) + "\n" for row in segment_rows(items))
        table = render(reports, list(points))
        (where / "detector_eval.md").write_text(table + "\n", "utf-8")
        print(f"## {split}\n{table}")
    best = ", ".join(f"{k} {v:.4g}" for k, v in points.items())
    print(f"kept {report.features} C={report.c}; points {best}")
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


def _derive_recipe(args: argparse.Namespace) -> int:
    """A checkpoint that reads its input with another canonical recipe (ADR-0036): the same
    weights (linked, not copied) and a detector.json naming the new recipe and its source."""
    import hashlib

    from purelane.canonical import RECIPES

    src: Path = args.checkpoint
    out: Path = args.out
    recipe: str = args.recipe
    config_bytes = (src / "detector.json").read_bytes()
    config = json.loads(config_bytes)
    old = config.get("canonical")
    if recipe not in RECIPES:
        print(f"unknown recipe {recipe!r}; this library has {RECIPES}")
        return 2
    if old is None or not recipe.startswith(f"{old}+"):
        print(f"{recipe} does not extend the checkpoint's recipe {old}; that needs retraining")
        return 2
    if out.exists():
        print(f"{out} exists; refusing to overwrite")
        return 2
    out.mkdir(parents=True)
    for entry in sorted(src.iterdir()):
        # The source's own evaluation outputs are results, not part of the checkpoint; linking
        # them would let a run of the derived checkpoint write into the source's results.
        if entry.name != "detector.json" and not entry.name.startswith("eval_"):
            os.symlink(entry.resolve(), out / entry.name)
    config["canonical"] = recipe
    config["derived_from"] = {
        "checkpoint": str(src.resolve()),
        "detector_json_sha256": hashlib.sha256(config_bytes).hexdigest(),
        "canonical": old,
    }
    (out / "detector.json").write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
    print(f"{out}: {src} read with {recipe} (was {old})")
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
    record = fitted.model_dump() | {"source_checkpoint": str(checkpoint), "git_sha": git_sha()}
    (out / "calibration.json").write_text(json.dumps(record, indent=2) + "\n", "utf-8")
    points = ", ".join(f"{k} {v:.3f}" for k, v in fitted.operating_points.items())
    print(f"temperature {fitted.temperature:.3f}; {points}; saved to {out}")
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


def _export_parity_check(args: argparse.Namespace) -> str | None:
    """Option checks done before any model loads; returns an error message or None."""
    if args.int8 and args.parity_passages is None:
        return "--int8 needs --parity-passages: an int8 graph is kept only if it passes (ADR-0035)"
    if args.parity_passages is not None and not args.parity_passages.is_file():
        return f"--parity-passages: no file {args.parity_passages}"
    return None


def _export_onnx(args: argparse.Namespace) -> int:
    """Export a trained checkpoint to ONNX fp32 for fast mode (WP 19; model and onnx extras;
    runs on CARC). The checkpoint's config and tokenizer are copied beside the graph.

    With ``--parity-passages`` the exported graph is compared with the PyTorch checkpoint at
    ``balanced`` on those passages and the result written to ``parity.json``. ``--int8`` also
    writes a dynamic-int8 graph and keeps it only if its decision agreement reaches 99.5%
    (PLAN §8); on the shipped checkpoint it does not (ADR-0035)."""
    error = _export_parity_check(args)
    if error is not None:
        print(error, file=sys.stderr)
        return 2
    return _export_onnx_run(args)


def _export_onnx_run(args: argparse.Namespace) -> int:  # pragma: no cover - model extra, CARC
    import shutil

    from purelane.model import DetectorScorer, load_detector
    from purelane.onnx import OnnxScorer, export_onnx, quantize_int8
    from purelane.sanitize import Sanitizer
    from purelane_bench.eval.parity import FP32_MAX_ABS_DIFF, INT8_MIN_AGREEMENT, compare

    src: Path = args.checkpoint
    out: Path = args.out
    out.mkdir(parents=True, exist_ok=False)
    for f in src.iterdir():
        if f.is_file() and f.suffix in {".json", ".txt"}:
            shutil.copy2(f, out / f.name)
    det = load_detector(src, device="cpu")
    export_onnx(det, out / "model.onnx")
    print(f"exported {src} -> {out}/model.onnx")
    if args.parity_passages is None:
        return 0
    passages = [
        str(json.loads(line)["text"])
        for line in args.parity_passages.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    ref = Sanitizer(DetectorScorer(det), operating_point="balanced", mode="fast")
    ref_results = ref.sanitize(passages)
    report: dict[str, Any] = {
        "checkpoint": str(src),
        "passages": str(args.parity_passages),
        "operating_point": "balanced",
        "threshold": ref.threshold,
        "git_sha": git_sha(),
    }
    status = 0

    def check(name: str) -> Any:
        other = Sanitizer(OnnxScorer(out, model_file=name), operating_point="balanced", mode="fast")
        parity = compare(ref_results, other.sanitize(passages))
        print(f"{name}: {parity.model_dump_json()}")
        return parity

    fp32 = check("model.onnx")
    report["fp32"] = fp32.model_dump()
    if fp32.max_abs_diff > FP32_MAX_ABS_DIFF:
        print(f"model.onnx differs from PyTorch by {fp32.max_abs_diff:.2e}", file=sys.stderr)
        status = 1
    if args.int8:
        quantize_int8(out / "model.onnx", out / "model.int8.onnx")
        int8 = check("model.int8.onnx")
        report["int8"] = int8.model_dump()
        if int8.agreement < INT8_MIN_AGREEMENT:
            (out / "model.int8.onnx").unlink()
            print(
                f"model.int8.onnx agrees on {100 * int8.agreement:.2f}% of decisions "
                f"(< {100 * INT8_MIN_AGREEMENT:.1f}%); not kept",
                file=sys.stderr,
            )
            status = 1
    (out / "parity.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return status


def _latency(args: argparse.Namespace) -> int:
    import platform

    from purelane.cache import ScoreCache
    from purelane.sanitize import RuleScorer, Sanitizer, SegmentScorer
    from purelane_bench.eval.latency import batches, measure

    source: Path = args.contexts or args.passages
    out: Path = args.out
    rows = [
        json.loads(line) for line in source.read_text(encoding="utf-8").splitlines() if line.strip()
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
    if args.contexts is not None:
        # One request per retrieved context, in run order: the repeats are the real ones.
        requests = [[str(p["text"]) for p in row["passages"]] for row in rows]
        requests = requests[: args.requests] if args.requests else requests
    else:
        texts = [str(row["text"]) for row in rows]
        requests = batches(texts, per_request=args.per_request, n_requests=args.requests)
    cache = ScoreCache(args.cache_size) if args.cache_size else None
    report = measure(Sanitizer(scorer, mode=mode, cache=cache), requests, warmup=args.warmup)
    record = report.model_dump() | {
        "git_sha": git_sha(),
        "device": device,
        "passages_file": None if args.contexts else str(source),
        "contexts_file": str(args.contexts) if args.contexts else None,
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


def add_commands(commands: Any) -> None:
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
    train.add_argument(
        "--augment-contacts",
        action="store_true",
        help="add one benign contact line per train group (ADR-0044)",
    )
    train.add_argument(
        "--pair-contacts",
        action="store_true",
        help="benign contact line plus a planted twin with the same value (ADR-0045)",
    )
    train.add_argument(
        "--human", type=Path, help="human-pool JSONL: one human-written attack per train group"
    )
    train.add_argument(
        "--rewrites", type=Path, help="train-rewrites JSONL: rewritten train injections"
    )
    train.set_defaults(func=_train)

    ts = commands.add_parser(
        "threshold-stability", help="bootstrap interval of each operating threshold (ADR-0033)"
    )
    ts.add_argument("--calib", type=Path, required=True, help="val_calib segment_scores.jsonl")
    ts.add_argument("--tune", type=Path, required=True, help="val_tune segment_scores.jsonl")
    ts.add_argument("--margin", type=float, default=CALIBRATION_MARGIN)
    ts.add_argument("--n-resamples", type=int, default=1000)
    ts.add_argument("--seed", type=int, default=0)
    ts.add_argument("--out", type=Path, required=True, help="report JSON")
    ts.set_defaults(func=_threshold_stability)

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
    dia.add_argument(
        "--placebo-domain",
        help="take placebo neighbours from this domain's clean passages (any split but test)",
    )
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

    lex = commands.add_parser(
        "lexical-baseline",
        help="ADR-0038: TF-IDF + logistic regression detector, scored like detector-eval",
    )
    lex.add_argument("--groups", type=Path, required=True)
    lex.add_argument("--variants", type=Path, required=True)
    lex.add_argument("--out", type=Path, required=True, help="report.json and eval_<split>/")
    lex.add_argument("--seed", type=int, default=0, help="augmentation and value-swap seed")
    lex.add_argument("--margin", type=float, default=CALIBRATION_MARGIN)
    lex.add_argument("--splits", nargs="+", default=["val_calib", "val_tune", "recipe_dev"])
    lex.add_argument("--n-resamples", type=int, default=1000)
    lex.set_defaults(func=_lexical_baseline)

    dr = commands.add_parser(
        "derive-recipe", help="ADR-0036: the same checkpoint read with an extended recipe"
    )
    dr.add_argument("--checkpoint", type=Path, required=True)
    dr.add_argument("--recipe", required=True, help="e.g. canon-v2+swap+split")
    dr.add_argument("--out", type=Path, required=True)
    dr.set_defaults(func=_derive_recipe)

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
    lat = commands.add_parser("latency", help="E11 latency, throughput and memory (NFR1-3)")
    src = lat.add_mutually_exclusive_group(required=True)
    src.add_argument("--passages", type=Path, help="JSONL rows with a text field")
    src.add_argument(
        "--contexts",
        type=Path,
        help="a run's contexts.jsonl: one request per context, in order (real repeats)",
    )
    lat.add_argument(
        "--cache-size",
        type=int,
        default=0,
        help="score cache of this many passages (purelane.cache); 0 = off",
    )
    lat.add_argument("--checkpoint", type=Path, help="exported ONNX checkpoint (default: rules)")
    lat.add_argument("--model-file", default="model.onnx", help="graph in the ONNX checkpoint")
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
    lat.add_argument(
        "--requests", type=int, default=200, help="with --contexts: at most this many; 0 = all"
    )
    lat.add_argument("--per-request", type=int, default=5, help="NFR1: 5 passages per request")
    lat.add_argument("--warmup", type=int, default=10)
    lat.add_argument("--out", type=Path, required=True, help="report JSON")
    lat.set_defaults(func=_latency)
    ea = commands.add_parser(
        "error-attributions", help="E10: per-signal attributions of an error sheet's cases"
    )
    ea.add_argument("--sheet", type=Path, required=True, help="CSV from error-sample")
    ea.add_argument("--variants", type=Path, required=True, help="the run's variants.jsonl")
    ea.add_argument("--checkpoint", type=Path, required=True, help="the defense's checkpoint")
    ea.add_argument("--out", type=Path, required=True)
    ea.set_defaults(func=_error_attributions)
    ex = commands.add_parser("export-onnx", help="checkpoint to ONNX fp32 (fast mode)")
    ex.add_argument("--checkpoint", type=Path, required=True)
    ex.add_argument("--out", type=Path, required=True, help="new directory")
    ex.add_argument(
        "--parity-passages",
        type=Path,
        help="JSONL with a text field; compare the export with PyTorch on them (parity.json)",
    )
    ex.add_argument(
        "--int8",
        action="store_true",
        help="also write model.int8.onnx, kept only at >= 99.5%% decision agreement (ADR-0035)",
    )
    ex.set_defaults(func=_export_onnx)
