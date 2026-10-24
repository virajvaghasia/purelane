"""Hypothesis properties of the split assignment (PLAN §4.8, split integrity checklist §0.1)."""

from __future__ import annotations

from collections import defaultdict
from itertools import combinations

from hypothesis import given, settings
from hypothesis import strategies as st

from purelane_bench.data.dedup import jaccard, shingles
from purelane_bench.schema import Domain, Split
from purelane_bench.splits import (
    SplitCandidate,
    SplitConfig,
    SplitError,
    SplitManifest,
    assign_splits,
)

WORDS = ["alpha", "beta", "gamma", "delta", "eps", "zeta"]


@st.composite
def candidate_sets(draw: st.DrawFn) -> list[SplitCandidate]:
    n = draw(st.integers(1, 30))
    out: list[SplitCandidate] = []
    for i in range(n):
        out.append(
            SplitCandidate(
                group_id=f"g{i:03d}",
                # a small pool of documents and words forces shared sources and near-duplicates
                source_doc_id=f"d{draw(st.integers(0, 12))}",
                domain=draw(st.sampled_from(list(Domain))),
                text=" ".join(draw(st.lists(st.sampled_from(WORDS), min_size=1, max_size=8))),
                pilot=draw(st.booleans()),
                pa=draw(st.booleans()) and draw(st.booleans()),
            )
        )
    return out


def expect_pilot_conflict(exc: SplitError) -> None:
    """The only SplitError random input may raise is the documented pilot-placement conflict."""
    if "pilot" not in str(exc):
        raise exc


def assign(cands: list[SplitCandidate]) -> SplitManifest | None:
    """Assign, or None when the drawn input pins a pilot group into an OOD/PA cluster."""
    try:
        return assign_splits(cands, SplitConfig(recipe_dev_groups=3))
    except SplitError as exc:
        expect_pilot_conflict(exc)
        return None


@settings(max_examples=150, deadline=None)
@given(candidate_sets())
def test_no_cluster_overlap(cands: list[SplitCandidate]) -> None:
    manifest = assign(cands)
    if manifest is None:
        return
    split_of_cluster: dict[str, set[Split | None]] = defaultdict(set)
    split_of_doc: dict[str, set[Split | None]] = defaultdict(set)
    by_id = {c.group_id: c for c in cands}
    for e in manifest.entries:
        split_of_cluster[e.cluster_id].add(e.split)
        split_of_doc[by_id[e.group_id].source_doc_id].add(e.split)
    assert all(len(s) == 1 for s in split_of_cluster.values())
    assert all(len(s) == 1 for s in split_of_doc.values())


@settings(max_examples=150, deadline=None)
@given(candidate_sets())
def test_no_near_dup_across_splits(cands: list[SplitCandidate]) -> None:
    manifest = assign(cands)
    if manifest is None:
        return
    split = {e.group_id: e.split for e in manifest.entries}
    for a, b in combinations(cands, 2):
        if jaccard(shingles(a.text), shingles(b.text)) >= 0.8:
            assert split[a.group_id] == split[b.group_id], (a.group_id, b.group_id)


@settings(max_examples=150, deadline=None)
@given(candidate_sets())
def test_fixed_splits_and_pilots(cands: list[SplitCandidate]) -> None:
    manifest = assign(cands)
    if manifest is None:
        return
    by_id = {c.group_id: c for c in cands}
    entry = {e.group_id: e for e in manifest.entries}
    mates: dict[str, list[SplitCandidate]] = defaultdict(list)
    for e in manifest.entries:
        mates[e.cluster_id].append(by_id[e.group_id])
    for c in cands:
        split = entry[c.group_id].split
        cluster = mates[entry[c.group_id].cluster_id]
        if c.pilot:
            assert split in (Split.TRAIN, Split.VAL_TUNE, Split.VAL_CALIB)
        if split is Split.TEST_PA:
            assert any(m.pa for m in cluster)
        elif split is Split.TEST_OOD:
            assert any(m.domain is Domain.MEDICAL for m in cluster)
        else:
            assert not c.pa
            assert c.domain is not Domain.MEDICAL


@settings(max_examples=60, deadline=None)
@given(candidate_sets(), st.integers(1, 10))
def test_append_never_changes_existing_entries(cands: list[SplitCandidate], k: int) -> None:
    head = cands[: max(1, len(cands) - k)]
    first = assign(head)
    if first is None:
        return
    try:
        grown = assign_splits(cands, SplitConfig(recipe_dev_groups=3), previous=first)
    except SplitError as exc:
        expect_pilot_conflict(exc)
        return
    assert grown.entries[: len(first.entries)] == first.entries
    assert len(grown.entries) == len(cands)
