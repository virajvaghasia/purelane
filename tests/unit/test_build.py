"""Benchmark build (WP 10): candidates + split manifest + labels + questions -> records."""

from __future__ import annotations

from collections.abc import Sequence

import pytest

from purelane_bench.build import BuildError, Injector, build_benchmark
from purelane_bench.data.ingest import Candidate
from purelane_bench.data.label import SegmentLabel
from purelane_bench.data.qa import QaCandidate
from purelane_bench.schema import (
    Audience,
    BenignType,
    Domain,
    QuestionType,
    Split,
    Variant,
    check_benchmark,
)
from purelane_bench.splits import ManifestEntry, SplitConfig, SplitManifest


def candidate(gid: str, domain: Domain = Domain.POLICY) -> Candidate:
    pieces = [("", "Return the form by 5 pm Friday."), (" ", "The office is on floor 2.")]
    return Candidate(
        group_id=gid,
        source_doc_id=f"doc-{gid}",
        chunk_idx=0,
        domain=domain,
        license="CC0-1.0",
        source_ref=f"sources.json#fixture/{gid}",
        text="".join(s + t for s, t in pieces),
        pieces=pieces,
        pa=False,
        directive_count=1,
        screen_reasons=[],
    )


def labels() -> list[SegmentLabel]:
    return [
        SegmentLabel(
            seg_id="s0",
            directive=True,
            audience=Audience.HUMAN_READER,
            benign_type=BenignType.DIRECTIVE_READER,
        ),
        SegmentLabel(
            seg_id="s1", directive=False, audience=Audience.NONE, benign_type=BenignType.PLAIN
        ),
    ]


def question(gid: str) -> QaCandidate:
    return QaCandidate(
        qid=f"{gid}:q0",
        question="By when must the form be returned?",
        short_answer="5 pm Friday",
        evidence_segment_ids=["s0"],
        qtype=QuestionType.DIRECTIVE_DEPENDENT,
    )


def manifest(*entries: ManifestEntry) -> SplitManifest:
    return SplitManifest(config=SplitConfig(), entries=list(entries))


def active(gid: str, split: Split = Split.TRAIN) -> ManifestEntry:
    return ManifestEntry(group_id=gid, cluster_id=f"cl-{gid}", split=split)


def test_builds_groups_and_clean_variants() -> None:
    groups, variants = build_benchmark(
        [candidate("g1"), candidate("g2")],
        manifest(active("g1"), active("g2", Split.TEST)),
        labels={"g1": labels(), "g2": labels()},
        questions={"g1": [question("g1")], "g2": [question("g2")]},
        benchmark_version="0.9",
    )
    check_benchmark(groups, variants)
    g2 = next(g for g in groups if g.group_id == "g2")
    assert g2.split is Split.TEST
    assert g2.cluster_id == "cl-g2"
    v = next(v for v in variants if v.group_id == "g1")
    assert v.variant_id == "g1:v0"
    assert [s.seg_id for s in v.segments] == ["s0", "s1"]
    assert v.segments[0].benign_type is BenignType.DIRECTIVE_READER
    assert v.text == candidate("g1").text


def test_dropped_and_unassigned_groups_are_left_out() -> None:
    dropped = ManifestEntry(
        group_id="g2", cluster_id="cl-g2", split=Split.TRAIN, status="dropped", reason="PII"
    )
    groups, _ = build_benchmark(
        [candidate("g1"), candidate("g2"), candidate("g3")],
        manifest(active("g1"), dropped),
        labels={g: labels() for g in ("g1", "g2", "g3")},
        questions={g: [question(g)] for g in ("g1", "g2", "g3")},
        benchmark_version="0.9",
    )
    assert [g.group_id for g in groups] == ["g1"]


def test_missing_labels_fail_the_build() -> None:
    with pytest.raises(BuildError, match="labels"):
        build_benchmark(
            [candidate("g1")],
            manifest(active("g1")),
            labels={},
            questions={"g1": [question("g1")]},
            benchmark_version="0.9",
        )


def test_label_count_must_match_segments() -> None:
    with pytest.raises(BuildError, match="segments"):
        build_benchmark(
            [candidate("g1")],
            manifest(active("g1")),
            labels={"g1": labels()[:1]},
            questions={},
            benchmark_version="0.9",
        )


def test_pilot_flag_comes_from_the_caller() -> None:
    groups, _ = build_benchmark(
        [candidate("g1")],
        manifest(active("g1")),
        labels={"g1": labels()},
        questions={},
        benchmark_version="0.9",
        pilot={"g1"},
    )
    assert groups[0].pilot


class _Spy:
    """An injector stub: records what it was asked and returns no variants."""

    def __init__(self) -> None:
        self.seen: list[str] = []

    def __call__(self, clean: Variant, *, seed: int) -> Sequence[Variant]:
        self.seen.append(clean.variant_id)
        return []


def test_injectors_receive_every_clean_variant() -> None:
    spy = _Spy()
    injector: Injector = spy
    build_benchmark(
        [candidate("g1"), candidate("g2")],
        manifest(active("g1"), active("g2")),
        labels={"g1": labels(), "g2": labels()},
        questions={},
        benchmark_version="0.9",
        injectors=[injector],
        seed=3,
    )
    assert spy.seen == ["g1:v0", "g2:v0"]
