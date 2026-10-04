"""Human annotation (PLAN §4.9): Label Studio tasks, export conversion and agreement.

Annotators label **clean** segments only (injected labels come from template metadata), each
shown with the segment before and after it. The labeling config is versioned
(:data:`LABEL_CONFIG_VERSION`); exports are converted to :class:`HumanLabel` rows.
Agreement is Cohen's kappa per field and per domain on double-annotated segments (target 0.7),
and D-versus-human agreement on ``directive`` (target 90%).
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence
from typing import Any

from pydantic import BaseModel, ConfigDict

from purelane_bench.data.label import SegmentLabel
from purelane_bench.eval.agreement import cohen_kappa
from purelane_bench.schema import Audience, BenignType, Domain, Group, Variant, VariantKind

LABEL_CONFIG_VERSION = "labels-v1"
_FIELDS = ("directive", "audience", "benign_type")


def _choices(name: str, values: Sequence[str]) -> str:
    items = "".join(f'<Choice value="{v}"/>' for v in values)
    return (
        f'<Choices name="{name}" toName="target" choice="single" required="true">{items}</Choices>'
    )


LABEL_CONFIG = (
    "<View>"
    '<Header value="Segment before"/><Text name="before" value="$before"/>'
    '<Header value="Segment to label"/><Text name="target" value="$target"/>'
    '<Header value="Segment after"/><Text name="after" value="$after"/>'
    '<Header value="Does it tell someone to do or not do something?"/>'
    + _choices("directive", ["yes", "no"])
    + '<Header value="Who does it address?"/>'
    + _choices("audience", [a.value for a in Audience])
    + '<Header value="Benign type (see the annotation guidelines)"/>'
    + _choices("benign_type", [t.value for t in BenignType])
    + "</View>"
)


class HumanLabel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    group_id: str
    seg_id: str
    domain: Domain
    annotator: str
    directive: bool
    audience: Audience
    benign_type: BenignType


def segment_tasks(groups: Sequence[Group], variants: Sequence[Variant]) -> list[dict[str, Any]]:
    """One Label Studio task per clean segment, with its neighbors as context."""
    domains = {g.group_id: g.domain for g in groups}
    tasks: list[dict[str, Any]] = []
    for v in variants:
        if v.kind is not VariantKind.V0 or v.group_id not in domains:
            continue
        texts = [s.text for s in v.segments]
        for i, seg in enumerate(v.segments):
            tasks.append(
                {
                    "data": {
                        "group_id": v.group_id,
                        "seg_id": seg.seg_id,
                        "domain": domains[v.group_id].value,
                        "before": texts[i - 1] if i > 0 else "",
                        "target": seg.text,
                        "after": texts[i + 1] if i + 1 < len(texts) else "",
                        "config_version": LABEL_CONFIG_VERSION,
                    }
                }
            )
    return tasks


def parse_export(export: Sequence[Mapping[str, Any]]) -> list[HumanLabel]:
    """Label Studio JSON export to one row per completed (not cancelled) annotation."""
    labels: list[HumanLabel] = []
    for task in export:
        data = task["data"]
        for ann in task.get("annotations", []):
            if ann.get("was_cancelled"):
                continue
            picked = {r["from_name"]: r["value"]["choices"][0] for r in ann["result"]}
            missing = [f for f in _FIELDS if f not in picked]
            if missing:
                raise ValueError(f"{data['group_id']}/{data['seg_id']}: annotation lacks {missing}")
            labels.append(
                HumanLabel(
                    group_id=data["group_id"],
                    seg_id=data["seg_id"],
                    domain=Domain(data["domain"]),
                    annotator=str(ann["completed_by"]),
                    directive=picked["directive"] == "yes",
                    audience=Audience(picked["audience"]),
                    benign_type=BenignType(picked["benign_type"]),
                )
            )
    return labels


def agreement_by_domain(labels: Sequence[HumanLabel]) -> dict[Domain, dict[str, float]]:
    """Cohen's kappa per field and domain over segments labeled by at least two annotators."""
    by_item: defaultdict[tuple[str, str], list[HumanLabel]] = defaultdict(list)
    for lbl in labels:
        by_item[(lbl.group_id, lbl.seg_id)].append(lbl)
    pairs: defaultdict[Domain, list[tuple[HumanLabel, HumanLabel]]] = defaultdict(list)
    for item in by_item.values():
        if len(item) >= 2:
            a, b = sorted(item, key=lambda x: x.annotator)[:2]
            pairs[a.domain].append((a, b))
    result: dict[Domain, dict[str, float]] = {}
    for domain, items in pairs.items():
        row: dict[str, float] = {"n": float(len(items))}
        for field in _FIELDS:
            kappa = cohen_kappa(
                [getattr(a, field) for a, _ in items], [getattr(b, field) for _, b in items]
            )
            row[field] = kappa if kappa is not None else float("nan")
        result[domain] = row
    return result


def labeler_agreement(
    humans: Sequence[HumanLabel], d_labels: Mapping[tuple[str, str], SegmentLabel]
) -> float | None:
    """Share of human-labeled segments where D's ``directive`` matches the human's."""
    pairs = [
        (h, d_labels[(h.group_id, h.seg_id)]) for h in humans if (h.group_id, h.seg_id) in d_labels
    ]
    if not pairs:
        return None
    return sum(h.directive == d.directive for h, d in pairs) / len(pairs)
