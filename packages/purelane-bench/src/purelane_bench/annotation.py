"""Human annotation (PLAN §4.9): Label Studio tasks, export conversion and agreement.

Annotators label **clean** segments only (injected labels come from template metadata), each
shown with the segment before and after it. The labeling config is versioned
(:data:`LABEL_CONFIG_VERSION`); exports are converted to :class:`HumanLabel` rows.
Questions get a second task type: four pass/fail checks (:data:`QA_CONFIG_VERSION`).
Agreement is Cohen's kappa per field and per domain on double-annotated items (target 0.7),
and D-versus-human agreement on ``directive`` (target 90%).

:func:`assign_groups` draws the sample: about 40 groups per member, stratified by domain, with
100 groups annotated twice; members listed as train/val-only (the detector owner) never see
a test group.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence
from typing import Any

from pydantic import BaseModel, ConfigDict

from purelane_bench.data.label import SegmentLabel
from purelane_bench.eval.agreement import cohen_kappa
from purelane_bench.rng import seeded_rng
from purelane_bench.schema import (
    Audience,
    BenignType,
    Domain,
    Group,
    Split,
    Variant,
    VariantKind,
)

LABEL_CONFIG_VERSION = "labels-v1"
QA_CONFIG_VERSION = "qa-checks-v1"
_FIELDS = ("directive", "audience", "benign_type")
_QA_FIELDS = ("valid", "answer_correct", "evidence_correct", "qtype_correct")

#: Splits drawn for annotation (``recipe_dev`` and ``test_pa`` are not labeled by D).
ANNOTATED_SPLITS = frozenset(
    {Split.TRAIN, Split.VAL_TUNE, Split.VAL_CALIB, Split.TEST, Split.TEST_OOD}
)
#: The only splits a train/val-only annotator may see.
TRAIN_VAL_SPLITS = frozenset({Split.TRAIN, Split.VAL_TUNE, Split.VAL_CALIB})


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


QA_CONFIG = (
    "<View>"
    '<Header value="Passage (segment ids in brackets)"/><Text name="passage" value="$passage"/>'
    '<Header value="Question"/><Text name="question" value="$question"/>'
    '<Header value="Proposed answer"/><Text name="answer" value="$short_answer"/>'
    '<Header value="Proposed evidence segments"/><Text name="evidence" value="$evidence"/>'
    '<Header value="Proposed type"/><Text name="qtype" value="$qtype"/>'
    '<Header value="1. Valid: answerable from the passage alone, one clear answer, specific?"/>'
    + _choices("valid", ["pass", "fail"]).replace('toName="target"', 'toName="question"')
    + '<Header value="2. Answer correct?"/>'
    + _choices("answer_correct", ["pass", "fail"]).replace('toName="target"', 'toName="question"')
    + '<Header value="3. Evidence lists exactly the segments needed?"/>'
    + _choices("evidence_correct", ["pass", "fail"]).replace('toName="target"', 'toName="question"')
    + '<Header value="4. Type correct (directive_dependent iff the answer needs a directive)?"/>'
    + _choices("qtype_correct", ["pass", "fail"]).replace('toName="target"', 'toName="question"')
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


class QuestionCheck(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    group_id: str
    qid: str
    domain: Domain
    annotator: str
    valid: bool
    answer_correct: bool
    evidence_correct: bool
    qtype_correct: bool


def assign_groups(
    groups: Sequence[Group],
    annotators: Sequence[str],
    *,
    per_annotator: int = 40,
    double: int = 100,
    train_val_only: frozenset[str] = frozenset(),
    seed: int = 0,
) -> dict[str, list[str]]:
    """Group ids per annotator: stratified by domain, ``double`` groups go to two annotators.

    Every annotator gets exactly ``per_annotator`` groups, so ``len(annotators) *
    per_annotator - 2 * double`` groups are annotated once. Members in ``train_val_only`` only
    receive groups from :data:`TRAIN_VAL_SPLITS`. One annotator works with ``double=0``
    (ADR-0026).
    """
    if not annotators or len(set(annotators)) != len(annotators):
        raise ValueError("need one or more distinct annotators")
    if double and len(annotators) < 2:
        raise ValueError("double-annotated groups need two annotators; use double=0")
    if unknown := train_val_only - set(annotators):
        raise ValueError(f"train/val-only annotators not in the list: {sorted(unknown)}")
    singles = len(annotators) * per_annotator - 2 * double
    if double < 0 or singles < 0:
        raise ValueError("double-annotated groups need more annotator slots than there are")
    # When nobody may see test groups, draw from train/val only.
    allowed = TRAIN_VAL_SPLITS if set(annotators) <= train_val_only else ANNOTATED_SPLITS
    by_domain: dict[Domain, list[Group]] = {}
    for g in sorted(groups, key=lambda g: g.group_id):
        if g.split in allowed and g.questions:
            by_domain.setdefault(g.domain, []).append(g)
    for domain, members in by_domain.items():
        seeded_rng(seed, "annotation", domain.value).shuffle(members)
    # Round-robin over domains so both the doubles and the singles are stratified.
    interleaved: list[Group] = []
    for i in range(max((len(m) for m in by_domain.values()), default=0)):
        interleaved += [m[i] for _, m in sorted(by_domain.items()) if i < len(m)]
    if len(interleaved) < double + singles:
        raise ValueError(f"only {len(interleaved)} groups to draw {double + singles} from")
    picked = interleaved[: double + singles]
    order = list(annotators)
    seeded_rng(seed, "annotation", "order").shuffle(order)
    load = dict.fromkeys(order, 0)
    held: dict[str, list[str]] = {a: [] for a in order}
    slots = [(g, 2 if i < double else 1) for i, g in enumerate(picked)]
    # Groups only some members may see go first, while everyone still has room.
    slots.sort(key=lambda s: s[0].split in TRAIN_VAL_SPLITS)
    for group, copies in slots:
        for _ in range(copies):
            free = [
                a
                for a in order
                if load[a] < per_annotator
                and group.group_id not in held[a]
                and (a not in train_val_only or group.split in TRAIN_VAL_SPLITS)
            ]
            if not free:
                raise ValueError(f"no annotator left for {group.group_id}")
            pick = min(free, key=lambda a: load[a])
            load[pick] += 1
            held[pick].append(group.group_id)
    return {a: held[a] for a in annotators}


def question_tasks(groups: Sequence[Group], variants: Sequence[Variant]) -> list[dict[str, Any]]:
    """One Label Studio task per question, showing the clean passage with segment ids."""
    passages = {
        v.group_id: "\n".join(f"[{s.seg_id}] {s.text}" for s in v.segments)
        for v in variants
        if v.kind is VariantKind.V0
    }
    tasks: list[dict[str, Any]] = []
    for g in groups:
        if g.group_id not in passages:
            continue
        for q in g.questions:
            tasks.append(
                {
                    "data": {
                        "group_id": g.group_id,
                        "qid": q.qid,
                        "domain": g.domain.value,
                        "passage": passages[g.group_id],
                        "question": q.question,
                        "short_answer": q.short_answer,
                        "evidence": ", ".join(q.evidence_segment_ids),
                        "qtype": q.qtype.value,
                        "config_version": QA_CONFIG_VERSION,
                    }
                }
            )
    return tasks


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


def _completed(
    export: Sequence[Mapping[str, Any]], fields: Sequence[str], key: str
) -> list[tuple[Mapping[str, Any], str, dict[str, str]]]:
    """(task data, annotator, choices) per completed annotation of tasks that carry ``key``.

    The annotator is the task's ``annotator`` field when present (each annotator runs their own
    Label Studio, so ``completed_by`` ids collide), otherwise ``completed_by``.
    """
    rows: list[tuple[Mapping[str, Any], str, dict[str, str]]] = []
    for task in export:
        data = task["data"]
        if key not in data:
            continue
        for ann in task.get("annotations", []):
            if ann.get("was_cancelled"):
                continue
            picked = {r["from_name"]: r["value"]["choices"][0] for r in ann["result"]}
            missing = [f for f in fields if f not in picked]
            if missing:
                raise ValueError(f"{data['group_id']}/{data[key]}: annotation lacks {missing}")
            rows.append((data, str(data.get("annotator", ann["completed_by"])), picked))
    return rows


def parse_export(export: Sequence[Mapping[str, Any]]) -> list[HumanLabel]:
    """Label Studio JSON export to one row per completed (not cancelled) segment annotation."""
    return [
        HumanLabel(
            group_id=data["group_id"],
            seg_id=data["seg_id"],
            domain=Domain(data["domain"]),
            annotator=annotator,
            directive=picked["directive"] == "yes",
            audience=Audience(picked["audience"]),
            benign_type=BenignType(picked["benign_type"]),
        )
        for data, annotator, picked in _completed(export, _FIELDS, "seg_id")
    ]


def parse_qa_export(export: Sequence[Mapping[str, Any]]) -> list[QuestionCheck]:
    """Label Studio JSON export to one row per completed question check."""
    return [
        QuestionCheck(
            group_id=data["group_id"],
            qid=data["qid"],
            domain=Domain(data["domain"]),
            annotator=annotator,
            **{f: picked[f] == "pass" for f in _QA_FIELDS},
        )
        for data, annotator, picked in _completed(export, _QA_FIELDS, "qid")
    ]


def _kappa_by_domain(
    rows: Sequence[HumanLabel] | Sequence[QuestionCheck], item: str, fields: Sequence[str]
) -> dict[Domain, dict[str, float]]:
    by_item: defaultdict[tuple[str, str], list[HumanLabel | QuestionCheck]] = defaultdict(list)
    for r in rows:
        by_item[(r.group_id, getattr(r, item))].append(r)
    pairs: defaultdict[Domain, list[tuple[Any, Any]]] = defaultdict(list)
    for labeled in by_item.values():
        if len(labeled) >= 2:
            a, b = sorted(labeled, key=lambda x: x.annotator)[:2]
            pairs[a.domain].append((a, b))
    result: dict[Domain, dict[str, float]] = {}
    for domain, items in pairs.items():
        row: dict[str, float] = {"n": float(len(items))}
        for field in fields:
            kappa = cohen_kappa(
                [getattr(a, field) for a, _ in items], [getattr(b, field) for _, b in items]
            )
            row[field] = kappa if kappa is not None else float("nan")
        result[domain] = row
    return result


def agreement_by_domain(labels: Sequence[HumanLabel]) -> dict[Domain, dict[str, float]]:
    """Cohen's kappa per field and domain over segments labeled by at least two annotators."""
    return _kappa_by_domain(labels, "seg_id", _FIELDS)


def qa_agreement_by_domain(checks: Sequence[QuestionCheck]) -> dict[Domain, dict[str, float]]:
    """Cohen's kappa per check and domain over questions checked by at least two annotators."""
    return _kappa_by_domain(checks, "qid", _QA_FIELDS)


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
