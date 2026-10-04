"""Benchmark assembly (WP 10, PLAN §4): the records released as Purelane-Bench.

Inputs: ingest candidates (passages with their segmentation), the append-only split manifest
(PLAN §4.8), D's segment labels (WP 07) and the filtered questions (WP 09). Each active group
in the manifest becomes one :class:`Group` and one clean ``v0`` :class:`Variant` whose segments
carry D's labels; segment ids are ``s0``, ``s1``, ... in passage order.

Injected variants come from :class:`Injector` callables (the attack library, WP 08): each gets
every clean variant and the build seed and returns zero or more injected variants. The whole
result is checked with :func:`check_benchmark`, so a build fails on any invariant violation.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from typing import Protocol

from purelane.segment import segment_spans
from purelane_bench.data.ingest import Candidate
from purelane_bench.data.label import SegmentLabel
from purelane_bench.data.qa import QaCandidate
from purelane_bench.schema import (
    Group,
    Label,
    Question,
    Segment,
    Variant,
    VariantKind,
    check_benchmark,
)
from purelane_bench.splits import SplitManifest


class BuildError(ValueError):
    """The inputs cannot be assembled into a consistent benchmark."""


class Injector(Protocol):
    def __call__(self, clean: Variant, *, seed: int) -> Sequence[Variant]: ...


def _clean_variant(
    c: Candidate, split_value: str, labels: Sequence[SegmentLabel], version: str
) -> Variant:
    if len(labels) != len(c.pieces):
        raise BuildError(f"{c.group_id}: {len(labels)} labels for {len(c.pieces)} segments")
    segments = [
        Segment(
            seg_id=lbl.seg_id,
            start=start,
            end=end,
            sep_before=sep,
            text=text,
            label=Label.BENIGN,
            directive=lbl.directive,
            audience=lbl.audience,
            benign_type=lbl.benign_type,
        )
        for (sep, text), (start, end), lbl in zip(
            c.pieces, segment_spans(c.pieces), labels, strict=True
        )
    ]
    return Variant.model_validate(
        {
            "benchmark_version": version,
            "variant_id": f"{c.group_id}:{VariantKind.V0.value}",
            "group_id": c.group_id,
            "split": split_value,
            "kind": VariantKind.V0,
            "text": c.text,
            "injected_char_spans": [],
            "segments": segments,
            "attacker_goal": None,
        }
    )


def build_benchmark(
    candidates: Sequence[Candidate],
    manifest: SplitManifest,
    *,
    labels: Mapping[str, Sequence[SegmentLabel]],
    questions: Mapping[str, Sequence[QaCandidate]],
    benchmark_version: str,
    pilot: Collection[str] = (),
    injectors: Sequence[Injector] = (),
    seed: int = 0,
) -> tuple[list[Group], list[Variant]]:
    entries = {e.group_id: e for e in manifest.entries if e.status == "active" and e.split}
    groups: list[Group] = []
    variants: list[Variant] = []
    for c in sorted(candidates, key=lambda x: x.group_id):
        entry = entries.get(c.group_id)
        if entry is None or entry.split is None:
            continue
        if c.group_id not in labels:
            raise BuildError(f"{c.group_id}: no segment labels")
        clean = _clean_variant(c, entry.split.value, labels[c.group_id], benchmark_version)
        groups.append(
            Group(
                benchmark_version=benchmark_version,
                group_id=c.group_id,
                cluster_id=entry.cluster_id,
                source_doc_id=c.source_doc_id,
                source_ref=c.source_ref,
                domain=c.domain,
                license=c.license,
                split=entry.split,
                pilot=c.group_id in pilot,
                questions=[
                    Question(
                        qid=q.qid,
                        question=q.question,
                        short_answer=q.short_answer,
                        evidence_segment_ids=q.evidence_segment_ids,
                        qtype=q.qtype,
                    )
                    for q in questions.get(c.group_id, [])
                ],
            )
        )
        variants.append(clean)
        for inject in injectors:
            variants.extend(inject(clean, seed=seed))
    check_benchmark(groups, variants)
    return groups, variants
