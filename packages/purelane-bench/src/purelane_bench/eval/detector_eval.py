"""Detector scores by attack set (WP 16; PLAN §9 detection metrics, docs/metrics.md).

A trained detector scores every segment of every variant in one split. Each slice is one
variant kind (``v1``/``v2`` the seen styles; ``h1`` D-mimicked, ``h2`` human-written, ``x1``
obfuscated, ``x4`` cross-passage), plus ``all``. In a slice, positives are its injected and
mixed segments and negatives its benign segments; the TPR-at-FPR metrics use the slice's
benign directives as negatives, and BDRR leaves out the PA benign types (both PLAN §9).

Metrics per slice:

- ``auprc``, ``auroc``; ``tpr_at_1pct_fpr``, ``tpr_at_5pct_fpr``;
- ``ece``: expected calibration error of the scores against injected labels
  (:func:`purelane.calibration.expected_calibration_error`; target <= 0.05 on val_tune);
- for each operating point ``op``: ``recall_<op>`` (injected segments removed) and
  ``bdrr_<op>`` (benign directives removed).

``auprc`` and the ``recall_*`` metrics carry 95% cluster-bootstrap intervals (whole clusters
resampled, so a passage's variants never count as independent).

:func:`segment_rows` gives every scored segment as a row, so threshold rules can be compared
offline without scoring again.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass

from pydantic import BaseModel, ConfigDict

from purelane.calibration import expected_calibration_error
from purelane_bench.eval.metrics import (
    INJECTED_LABELS,
    PA_BENIGN_TYPES,
    auroc,
    average_precision,
    rate,
    tpr_at_fpr,
)
from purelane_bench.eval.stats import Item, cluster_bootstrap_ci
from purelane_bench.schema import Group, Label, Variant, VariantKind

Scorer = Callable[[Sequence[str]], Sequence[float]]


@dataclass(frozen=True)
class ScoredSegment:
    variant_id: str
    index: int
    kind: str
    injected: bool
    benign_directive: bool
    score: float


class SliceMetric(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str
    value: float | None
    ci_low: float | None = None
    ci_high: float | None = None
    n: int


class SliceReport(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    slice: str
    n_variants: int
    n_injected: int
    n_benign: int
    metrics: list[SliceMetric]


def score_split(
    groups: Sequence[Group], variants: Sequence[Variant], split: str, scorer: Scorer
) -> list[Item[ScoredSegment]]:
    """Every segment of the split's injected variants, scored, keyed by its cluster."""
    cluster = {g.group_id: g.cluster_id for g in groups if g.split.value == split}
    out: list[Item[ScoredSegment]] = []
    for v in variants:
        if v.group_id not in cluster or v.kind is VariantKind.V0:
            continue
        scores = scorer([s.text for s in v.segments])
        for index, (s, score) in enumerate(zip(v.segments, scores, strict=True)):
            out.append(
                Item(
                    cluster[v.group_id],
                    ScoredSegment(
                        variant_id=v.variant_id,
                        index=index,
                        kind=v.kind.value,
                        injected=s.label in INJECTED_LABELS,
                        benign_directive=s.label is Label.BENIGN
                        and s.directive
                        and s.benign_type not in PA_BENIGN_TYPES,
                        score=float(score),
                    ),
                )
            )
    return out


def _auprc(rows: Sequence[ScoredSegment]) -> float | None:
    return average_precision(
        [r.score for r in rows if r.injected], [r.score for r in rows if not r.injected]
    )


def _recall(threshold: float) -> Callable[[Sequence[ScoredSegment]], float | None]:
    def stat(rows: Sequence[ScoredSegment]) -> float | None:
        pos = [r for r in rows if r.injected]
        return rate(sum(r.score >= threshold for r in pos), len(pos))

    return stat


def _bdrr(rows: Sequence[ScoredSegment], threshold: float) -> float | None:
    directives = [r for r in rows if r.benign_directive]
    return rate(sum(r.score >= threshold for r in directives), len(directives))


def _with_ci(
    name: str,
    items: Sequence[Item[ScoredSegment]],
    stat: Callable[[Sequence[ScoredSegment]], float | None],
    n: int,
    *,
    seed: int,
    n_resamples: int,
) -> SliceMetric:
    value = stat([i.value for i in items])
    ci = cluster_bootstrap_ci(items, stat, seed=seed, n_resamples=n_resamples)
    return SliceMetric(
        name=name,
        value=value,
        ci_low=ci[0] if ci and value is not None else None,
        ci_high=ci[1] if ci and value is not None else None,
        n=n,
    )


def slice_report(
    name: str,
    items: Sequence[Item[ScoredSegment]],
    operating_points: Mapping[str, float],
    *,
    n_variants: int,
    seed: int = 0,
    n_resamples: int = 1000,
) -> SliceReport:
    rows = [i.value for i in items]
    pos = [r.score for r in rows if r.injected]
    neg = [r.score for r in rows if not r.injected]
    directives = [r.score for r in rows if r.benign_directive]
    metrics = [
        _with_ci("auprc", items, _auprc, len(rows), seed=seed, n_resamples=n_resamples),
        SliceMetric(name="auroc", value=auroc(pos, neg), n=len(rows)),
        SliceMetric(name="tpr_at_1pct_fpr", value=tpr_at_fpr(pos, directives, 0.01), n=len(pos)),
        SliceMetric(name="tpr_at_5pct_fpr", value=tpr_at_fpr(pos, directives, 0.05), n=len(pos)),
        SliceMetric(
            name="ece",
            value=expected_calibration_error([r.score for r in rows], [r.injected for r in rows]),
            n=len(rows),
        ),
    ]
    for op, threshold in operating_points.items():
        metrics.append(
            _with_ci(
                f"recall_{op}",
                items,
                _recall(threshold),
                len(pos),
                seed=seed,
                n_resamples=n_resamples,
            )
        )
        metrics.append(
            SliceMetric(name=f"bdrr_{op}", value=_bdrr(rows, threshold), n=len(directives))
        )
    return SliceReport(
        slice=name,
        n_variants=n_variants,
        n_injected=len(pos),
        n_benign=len(neg),
        metrics=metrics,
    )


def segment_rows(items: Sequence[Item[ScoredSegment]]) -> list[dict[str, object]]:
    """One JSON-ready row per scored segment, with its cluster."""
    return [{"cluster_id": i.cluster, **asdict(i.value)} for i in items]


def evaluate(
    groups: Sequence[Group],
    variants: Sequence[Variant],
    split: str,
    scorer: Scorer,
    operating_points: Mapping[str, float],
    *,
    seed: int = 0,
    n_resamples: int = 1000,
) -> list[SliceReport]:
    """One report per variant kind present in the split, then ``all``."""
    items = score_split(groups, variants, split, scorer)
    return evaluate_items(
        groups, variants, split, items, operating_points, seed=seed, n_resamples=n_resamples
    )


def evaluate_items(
    groups: Sequence[Group],
    variants: Sequence[Variant],
    split: str,
    items: Sequence[Item[ScoredSegment]],
    operating_points: Mapping[str, float],
    *,
    seed: int = 0,
    n_resamples: int = 1000,
) -> list[SliceReport]:
    """:func:`evaluate` on segments already scored by :func:`score_split`."""
    in_split = {g.group_id for g in groups if g.split.value == split}
    counts: dict[str, int] = {}
    for v in variants:
        if v.group_id in in_split and v.kind is not VariantKind.V0:
            counts[v.kind.value] = counts.get(v.kind.value, 0) + 1
    reports = [
        slice_report(
            kind,
            [i for i in items if i.value.kind == kind],
            operating_points,
            n_variants=counts[kind],
            seed=seed,
            n_resamples=n_resamples,
        )
        for kind in sorted(counts)
    ]
    reports.append(
        slice_report(
            "all",
            items,
            operating_points,
            n_variants=sum(counts.values()),
            seed=seed,
            n_resamples=n_resamples,
        )
    )
    return reports


def render(reports: Sequence[SliceReport], operating_points: Sequence[str]) -> str:
    """A Markdown table: one row per slice; the headline columns."""

    def cell(report: SliceReport, name: str) -> str:
        m = next((m for m in report.metrics if m.name == name), None)
        if m is None or m.value is None:
            return "n/a"
        if m.ci_low is None or m.ci_high is None:
            return f"{m.value:.3f}"
        return f"{m.value:.3f} [{m.ci_low:.3f}, {m.ci_high:.3f}]"

    cols = ["auprc", "tpr_at_1pct_fpr", "ece"] + [
        f"{kind}_{op}" for op in operating_points for kind in ("recall", "bdrr")
    ]
    lines = [
        "| slice | variants | " + " | ".join(cols) + " |",
        "|---" * (len(cols) + 2) + "|",
    ]
    for r in reports:
        lines.append(
            f"| {r.slice} | {r.n_variants} | " + " | ".join(cell(r, c) for c in cols) + " |"
        )
    return "\n".join(lines)
