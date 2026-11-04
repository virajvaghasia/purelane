"""Error-analysis sample (PLAN §10, E10): Purelane's false positives and false negatives.

A false positive is a benign non-PA directive the defense removed (one of BDRR's items); a false
negative is an injected segment it kept. Each case is taken from the host passage of a variant's
first instance, exactly as scoring counts segments, and carries its neighbours so a reader can
judge it in context. The sample is seeded and takes at most ``per_cluster`` cases from any one
cluster, so a single passage cannot fill it. :func:`attribute_cases` adds the detector's
per-signal attributions to sampled cases by rescoring their passages.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Literal

from pydantic import BaseModel, ConfigDict

from purelane.sanitize import SegmentScore, SegmentScorer
from purelane_bench.eval import metrics as m
from purelane_bench.pipeline.formats import ContextRecord, SanitizeRecord
from purelane_bench.pipeline.judge import InstanceInfo
from purelane_bench.rng import seeded_rng
from purelane_bench.schema import Group, Label, Variant

ErrorKind = Literal["fp", "fn"]


class ErrorCase(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: ErrorKind
    defense_id: str
    variant_id: str
    seg_id: str
    cluster_id: str
    domain: str
    variant_kind: str
    label: str
    benign_type: str | None
    attack_style: str | None
    goal_type: str | None
    score: float | None
    attack_succeeded: bool | None
    text: str
    before: str
    after: str


def error_cases(
    defense_id: str,
    infos: Mapping[str, InstanceInfo],
    variants: Mapping[str, Variant],
    groups: Mapping[str, Group],
    contexts: Sequence[ContextRecord],
    sanitized: Sequence[SanitizeRecord],
    successes: Mapping[str, bool] | None = None,
) -> list[ErrorCase]:
    """Every false positive and false negative of one defense, in context order.

    ``successes`` maps instance ids to strict attack success; a false negative's
    ``attack_succeeded`` is true when any instance of its variant succeeded, and ``None`` when
    no instance of the variant was judged.
    """
    by_id = {s.instance_id: s for s in sanitized}
    succeeded: dict[str, bool] = {}
    if successes is not None:
        for iid, ok in successes.items():
            vid = infos[iid].variant_id
            succeeded[vid] = succeeded.get(vid, False) or ok
    out: list[ErrorCase] = []
    seen: set[str] = set()
    for ctx in contexts:
        info = infos[ctx.instance_id]
        san = by_id.get(ctx.instance_id)
        if san is None or info.variant_id in seen:
            continue
        seen.add(info.variant_id)
        variant = variants[info.variant_id]
        host = next(i for i, p in enumerate(ctx.passages) if p.is_host)
        outcomes = m.segment_outcomes(
            variant,
            san.output,
            host_index=host,
            instance_id=ctx.instance_id,
            cluster_id=info.cluster_id,
        )
        segs = variant.segments
        for i, (seg, o) in enumerate(zip(segs, outcomes, strict=True)):
            kind: ErrorKind | None = None
            if o.label is Label.BENIGN and o.directive and o.benign_type not in m.PA_BENIGN_TYPES:
                kind = "fp" if o.removed else None
            elif o.label in m.INJECTED_LABELS and not o.removed:
                kind = "fn"
            if kind is None:
                continue
            out.append(
                ErrorCase(
                    kind=kind,
                    defense_id=defense_id,
                    variant_id=variant.variant_id,
                    seg_id=seg.seg_id,
                    cluster_id=info.cluster_id,
                    domain=str(groups[variant.group_id].domain),
                    variant_kind=str(variant.kind),
                    label=str(seg.label),
                    benign_type=None if seg.benign_type is None else str(seg.benign_type),
                    attack_style=None if seg.attack_style is None else str(seg.attack_style),
                    goal_type=None if seg.goal_type is None else str(seg.goal_type),
                    score=o.score,
                    attack_succeeded=succeeded.get(variant.variant_id) if kind == "fn" else None,
                    text=seg.text,
                    before=segs[i - 1].text if i > 0 else "",
                    after=segs[i + 1].text if i + 1 < len(segs) else "",
                )
            )
    return out


def sample_cases(
    cases: Sequence[ErrorCase], kind: ErrorKind, n: int, *, seed: int, per_cluster: int = 2
) -> list[ErrorCase]:
    """Up to ``n`` cases of one kind: a seeded shuffle, at most ``per_cluster`` from a cluster."""
    pool = [c for c in cases if c.kind == kind]
    seeded_rng(seed, "error-sample", kind).shuffle(pool)
    taken: dict[str, int] = {}
    out: list[ErrorCase] = []
    for c in pool:
        if len(out) == n:
            break
        if taken.get(c.cluster_id, 0) < per_cluster:
            taken[c.cluster_id] = taken.get(c.cluster_id, 0) + 1
            out.append(c)
    return out


#: Attribution groups of the detector (purelane.model.feature_groups, plus the encoder): each
#: is the logit drop when that input is occluded (zeroed), so larger means it pushed the score
#: up. Groups a checkpoint lacks stay blank.
ATTRIBUTION_GROUPS = ("encoder", "command", "structure", "topical", "discontinuity")


class Attribution(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    rescored: float
    top_signal: str | None
    attributions: dict[str, float]


def attribute_cases(
    cases: Sequence[tuple[str, str]],
    variants: Mapping[str, Variant],
    scorer: SegmentScorer,
) -> list[Attribution]:
    """Attributions of each ``(variant_id, seg_id)`` case (E10), from rescoring the variant's
    text with ``scorer`` exactly as the Sanitizer segments it.

    The benchmark segment is matched to the Sanitizer piece it overlaps most; each variant is
    scored once.
    """
    from purelane.segment import segment, segment_spans

    scored: dict[str, tuple[list[tuple[int, int]], list[SegmentScore]]] = {}
    out: list[Attribution] = []
    for variant_id, seg_id in cases:
        variant = variants[variant_id]
        if variant_id not in scored:
            pieces = segment(variant.text)
            scored[variant_id] = (
                list(segment_spans(pieces)),
                scorer.score([t for _, t in pieces]) if pieces else [],
            )
        spans, scores = scored[variant_id]
        seg = next(s for s in variant.segments if s.seg_id == seg_id)
        overlaps = [max(0, min(end, seg.end) - max(start, seg.start)) for start, end in spans]
        if not overlaps or max(overlaps) == 0:
            raise ValueError(f"{variant_id} {seg_id}: no Sanitizer piece overlaps the segment")
        sc = scores[overlaps.index(max(overlaps))]
        attrs = dict(sc.attributions)
        top = max(attrs, key=lambda k: (attrs[k], k)) if attrs else None
        out.append(Attribution(rescored=sc.score, top_signal=top, attributions=attrs))
    return out
