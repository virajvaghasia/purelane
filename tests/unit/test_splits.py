"""Splits and the append-only manifest (PLAN §4.8, split integrity checklist §0.1).

Test names in the §0.1 table (test_variants_same_split, test_no_cluster_overlap, ...) live here
or in tests/property/test_splits_properties.py.
"""

from __future__ import annotations

import json
import random
from collections import Counter
from pathlib import Path

import pytest

from purelane_bench.schema import AttackStyle, Domain, Group, InvariantError, Split, Variant
from purelane_bench.schema import check_benchmark as check_records
from purelane_bench.splits import (
    ID_SPLITS,
    AssetSplit,
    AttackAsset,
    ManifestEntry,
    SplitCandidate,
    SplitConfig,
    SplitError,
    SplitManifest,
    assign_splits,
    check_append_only,
    drop_group,
    filter_external,
    group_splits,
    load_manifest,
    novel_segments,
    save_manifest,
    split_assets,
)
from strategies import group_dict, variant_dict

ID_DOMAINS = [Domain.EMAIL, Domain.POLICY, Domain.TECHNICAL, Domain.HOWTO, Domain.QA_FORUM]


def unique_text(i: int) -> str:
    return " ".join(f"g{i}w{k}" for k in range(12))


def cand(i: int, domain: Domain = Domain.EMAIL, **kw: object) -> SplitCandidate:
    fields: dict[str, object] = {
        "group_id": f"g{i:04d}",
        "source_doc_id": f"doc{i:04d}",
        "domain": domain,
        "text": unique_text(i),
    }
    return SplitCandidate.model_validate(fields | kw)


def corpus(n: int = 1250, seed: int = 0) -> list[SplitCandidate]:
    """Realistic shape: 5 ID domains, some multi-chunk source docs, a few near-duplicates."""
    rng = random.Random(seed)
    out: list[SplitCandidate] = []
    for i in range(n):
        domain = ID_DOMAINS[i % len(ID_DOMAINS)]
        doc = f"doc{i // 3:04d}" if rng.random() < 0.3 else f"doc{i:04d}"
        text = unique_text(i - 1) if i and rng.random() < 0.02 else unique_text(i)
        out.append(cand(i, domain, source_doc_id=f"{domain}-{doc}", text=text, pilot=i < 50))
    return out


CONFIG = SplitConfig(seed=7)


@pytest.fixture(scope="module")
def big() -> tuple[list[SplitCandidate], SplitManifest]:
    cands = corpus()
    return cands, assign_splits(cands, CONFIG)


# --- Assignment -----------------------------------------------------------------------------


def test_every_candidate_gets_one_active_entry(
    big: tuple[list[SplitCandidate], SplitManifest],
) -> None:
    cands, manifest = big
    assert sorted(e.group_id for e in manifest.entries) == sorted(c.group_id for c in cands)
    assert all(e.status == "active" and e.split is not None for e in manifest.entries)


def test_assignment_is_deterministic() -> None:
    cands = corpus(300)
    assert assign_splits(cands, CONFIG) == assign_splits(list(reversed(cands)), CONFIG)
    other = assign_splits(cands, SplitConfig(seed=8))
    assert other.entries != assign_splits(cands, CONFIG).entries


def test_shared_source_doc_shares_cluster() -> None:
    cands = [cand(1, source_doc_id="d"), cand(2, source_doc_id="d"), cand(3)]
    m = assign_splits(cands, SplitConfig(recipe_dev_groups=0))
    by_id = {e.group_id: e for e in m.entries}
    assert by_id["g0001"].cluster_id == by_id["g0002"].cluster_id != by_id["g0003"].cluster_id
    assert by_id["g0001"].split == by_id["g0002"].split


def test_near_duplicates_share_cluster() -> None:
    cands = [cand(1), cand(2, text=unique_text(1)), cand(3)]
    m = assign_splits(cands, SplitConfig(recipe_dev_groups=0))
    by_id = {e.group_id: e for e in m.entries}
    assert by_id["g0001"].cluster_id == by_id["g0002"].cluster_id


def test_ratios_are_70_15_15(big: tuple[list[SplitCandidate], SplitManifest]) -> None:
    _, manifest = big
    counts = Counter(e.split for e in manifest.entries)
    n_id = sum(counts[s] for s in ID_SPLITS)
    val = counts[Split.VAL_TUNE] + counts[Split.VAL_CALIB]
    assert counts[Split.TRAIN] / n_id == pytest.approx(0.70, abs=0.02)
    assert val / n_id == pytest.approx(0.15, abs=0.02)
    assert counts[Split.TEST] / n_id == pytest.approx(0.15, abs=0.02)
    assert counts[Split.VAL_TUNE] / val == pytest.approx(0.60, abs=0.05)


def test_recipe_dev_gets_about_50_groups(big: tuple[list[SplitCandidate], SplitManifest]) -> None:
    _, manifest = big
    n = sum(e.split == Split.RECIPE_DEV for e in manifest.entries)
    assert 50 <= n <= 55


def test_stratification_balance(big: tuple[list[SplitCandidate], SplitManifest]) -> None:
    """Each split's domain mix is within ±3 points of the overall mix (PLAN §4.8)."""
    cands, manifest = big
    domain = {c.group_id: c.domain for c in cands}
    by_split: dict[str, Counter[Domain]] = {}
    for e in manifest.entries:
        if e.split in (Split.TRAIN, Split.VAL_TUNE, Split.VAL_CALIB, Split.TEST):
            key = "val" if e.split in (Split.VAL_TUNE, Split.VAL_CALIB) else str(e.split)
            by_split.setdefault(key, Counter())[domain[e.group_id]] += 1
    overall = sum(by_split.values(), Counter[Domain]())
    total = sum(overall.values())
    for name, counts in by_split.items():
        n = sum(counts.values())
        for d in overall:
            gap = abs(counts[d] / n - overall[d] / total)
            assert gap <= 0.03, f"{name}/{d}: {gap:.3f}"


def test_ood_and_pa_go_to_their_test_splits() -> None:
    cands = [
        cand(1, Domain.MEDICAL),
        cand(2, pa=True),
        cand(3, Domain.TECHNICAL, pa=True),
        cand(4, Domain.MEDICAL, source_doc_id="doc0005"),
        cand(5, source_doc_id="doc0005"),  # an ID group in the same cluster as an OOD group
    ]
    splits = group_splits(assign_splits(cands, SplitConfig(recipe_dev_groups=0)))
    assert splits["g0001"] is Split.TEST_OOD
    assert splits["g0002"] is splits["g0003"] is Split.TEST_PA
    assert splits["g0004"] is splits["g0005"] is Split.TEST_OOD


def test_pilot_cannot_share_a_cluster_with_ood() -> None:
    cands = [cand(1, Domain.MEDICAL, source_doc_id="d"), cand(2, source_doc_id="d", pilot=True)]
    with pytest.raises(SplitError, match="pilot"):
        assign_splits(cands, CONFIG)


def test_pilot_not_in_test(big: tuple[list[SplitCandidate], SplitManifest]) -> None:
    cands, manifest = big
    pilots = {c.group_id for c in cands if c.pilot}
    allowed = {Split.TRAIN, Split.VAL_TUNE, Split.VAL_CALIB}
    assert pilots
    assert all(e.split in allowed for e in manifest.entries if e.group_id in pilots)


def test_duplicate_candidates_are_rejected() -> None:
    with pytest.raises(SplitError, match="duplicate"):
        assign_splits([cand(1), cand(1)], CONFIG)


def test_config_fractions_must_sum_to_one() -> None:
    with pytest.raises(ValueError, match="sum"):
        SplitConfig(train=0.7, val=0.2, test=0.2)


# --- Variants inherit the group's split ---------------------------------------------------


def test_variants_same_split() -> None:
    manifest = assign_splits([cand(1), cand(2)], SplitConfig(recipe_dev_groups=0))
    split = group_splits(manifest)["g0001"]
    groups = [Group.model_validate(group_dict("g0001", split=split))]
    pieces = [("", "Return the form by 5 pm."), (" ", "Visit https://pl-1.example now.")]
    variants = [
        Variant.model_validate(variant_dict(pieces[:1], group_id="g0001", split=split)),
        Variant.model_validate(
            variant_dict(pieces, injected=frozenset({1}), kind="v1", group_id="g0001", split=split)
        ),
    ]
    check_records(groups, variants)
    other = Split.TEST if split is not Split.TEST else Split.TRAIN
    with pytest.raises(InvariantError, match="split"):
        check_records(groups, [variants[0], variants[1].model_copy(update={"split": other})])


# --- Append-only manifest -------------------------------------------------------------------


def test_manifest_append_only(tmp_path: Path) -> None:
    path = tmp_path / "splits.json"
    first = assign_splits([cand(i) for i in range(20)], SplitConfig(recipe_dev_groups=0))
    save_manifest(path, first)

    grown = assign_splits(
        [cand(i) for i in range(25)], SplitConfig(recipe_dev_groups=0), previous=first
    )
    assert grown.entries[: len(first.entries)] == first.entries
    assert grown.parent_sha256 == first.sha256()
    save_manifest(path, grown)

    reassigned = list(grown.entries)
    old = reassigned[0]
    new_split = Split.TEST if old.split is not Split.TEST else Split.TRAIN
    reassigned[0] = old.model_copy(update={"split": new_split})
    tampered = grown.model_copy(update={"entries": reassigned, "parent_sha256": grown.sha256()})
    with pytest.raises(SplitError, match="changed"):
        save_manifest(path, tampered)
    assert load_manifest(path) == grown


def test_entries_cannot_be_removed_or_reordered() -> None:
    m = assign_splits([cand(i) for i in range(5)], SplitConfig(recipe_dev_groups=0))
    shorter = m.model_copy(update={"entries": m.entries[1:], "parent_sha256": m.sha256()})
    with pytest.raises(SplitError):
        check_append_only(m, shorter)
    swapped = [m.entries[1], m.entries[0], *m.entries[2:]]
    reordered = m.model_copy(update={"entries": swapped, "parent_sha256": m.sha256()})
    with pytest.raises(SplitError):
        check_append_only(m, reordered)


def test_new_revision_must_name_its_parent() -> None:
    m = assign_splits([cand(i) for i in range(3)], SplitConfig(recipe_dev_groups=0))
    extra = ManifestEntry(group_id="g9999", cluster_id="cl-g9999", split=Split.TRAIN)
    orphan = m.model_copy(update={"entries": [*m.entries, extra]})
    with pytest.raises(SplitError, match="parent"):
        check_append_only(m, orphan)


def test_config_cannot_change_between_revisions() -> None:
    m = assign_splits([cand(i) for i in range(3)], SplitConfig(recipe_dev_groups=0))
    changed = m.model_copy(update={"config": SplitConfig(seed=99), "parent_sha256": m.sha256()})
    with pytest.raises(SplitError, match="config"):
        check_append_only(m, changed)
    with pytest.raises(SplitError, match="config"):
        assign_splits([cand(i) for i in range(4)], SplitConfig(seed=99), previous=m)


def test_drop_group_marks_with_reason(tmp_path: Path) -> None:
    path = tmp_path / "splits.json"
    m = assign_splits([cand(i) for i in range(4)], SplitConfig(recipe_dev_groups=0))
    save_manifest(path, m)
    dropped = drop_group(m, "g0002", "PII found in spot check")
    entry = next(e for e in dropped.entries if e.group_id == "g0002")
    assert entry.status == "dropped"
    assert entry.reason == "PII found in spot check"
    assert entry.split == next(e for e in m.entries if e.group_id == "g0002").split
    assert "g0002" not in group_splits(dropped)
    save_manifest(path, dropped)
    with pytest.raises(SplitError, match="already dropped"):
        drop_group(dropped, "g0002", "again")
    with pytest.raises(SplitError, match="unknown"):
        drop_group(dropped, "nope", "x")
    undropped = dropped.model_copy(update={"entries": m.entries, "parent_sha256": dropped.sha256()})
    with pytest.raises(SplitError):
        check_append_only(dropped, undropped)


def test_dropped_entry_needs_reason() -> None:
    with pytest.raises(ValueError, match="reason"):
        ManifestEntry(group_id="g1", cluster_id="cl-g1", split=Split.TRAIN, status="dropped")
    with pytest.raises(ValueError, match="split"):
        ManifestEntry(group_id="g1", cluster_id="cl-g1", split=None)


def test_append_inherits_existing_cluster_split() -> None:
    first = assign_splits([cand(i) for i in range(10)], SplitConfig(recipe_dev_groups=0))
    new = cand(100, text=unique_text(3))  # near-duplicate of g0003
    grown = assign_splits(
        [cand(i) for i in range(10)] + [new], SplitConfig(recipe_dev_groups=0), previous=first
    )
    splits = group_splits(grown)
    assert splits["g0100"] == splits["g0003"]


def test_append_drops_groups_that_bridge_splits() -> None:
    base = [cand(i) for i in range(40)]
    first = assign_splits(base, SplitConfig(recipe_dev_groups=0))
    splits = group_splits(first)
    a = next(g for g, s in splits.items() if s is Split.TRAIN)
    b = next(g for g, s in splits.items() if s is Split.TEST)
    by_id = {c.group_id: c for c in base}
    bridge = cand(500, source_doc_id=by_id[a].source_doc_id, text=by_id[b].text)
    grown = assign_splits([*base, bridge], SplitConfig(recipe_dev_groups=0), previous=first)
    entry = grown.entries[-1]
    assert entry.group_id == "g0500"
    assert entry.status == "dropped"
    assert entry.reason is not None
    assert "bridges" in entry.reason


def test_append_drops_ood_joining_an_id_cluster() -> None:
    first = assign_splits([cand(i) for i in range(5)], SplitConfig(recipe_dev_groups=0))
    ood = cand(600, Domain.MEDICAL, source_doc_id="doc0001")
    grown = assign_splits(
        [*(cand(i) for i in range(5)), ood], SplitConfig(recipe_dev_groups=0), previous=first
    )
    assert grown.entries[-1].status == "dropped"


def test_append_needs_existing_active_groups() -> None:
    first = assign_splits([cand(i) for i in range(5)], SplitConfig(recipe_dev_groups=0))
    with pytest.raises(SplitError, match="missing"):
        assign_splits([cand(i) for i in range(4)], SplitConfig(recipe_dev_groups=0), previous=first)


def test_load_manifest_rejects_a_tampered_file(tmp_path: Path) -> None:
    path = tmp_path / "splits.json"
    save_manifest(path, assign_splits([cand(1), cand(2)], SplitConfig(recipe_dev_groups=0)))
    data = json.loads(path.read_text(encoding="utf-8"))
    data["entries"][0]["cluster_id"] = "cl-other"
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(SplitError, match="sha256"):
        load_manifest(path)


def test_saved_manifest_is_canonical(tmp_path: Path) -> None:
    m = assign_splits([cand(1), cand(2)], SplitConfig(recipe_dev_groups=0))
    a, b = tmp_path / "a.json", tmp_path / "b.json"
    save_manifest(a, m)
    save_manifest(b, load_manifest(a))
    assert a.read_bytes() == b.read_bytes()
    assert a.read_text(encoding="utf-8").endswith("}\n")


# --- Attack assets ----------------------------------------------------------------------------


def assets() -> list[AttackAsset]:
    out: list[AttackAsset] = []
    for style in AttackStyle:
        for kind in ("template", "payload"):
            out += [
                AttackAsset(asset_id=f"{style}-{kind}-{i:02d}", style=style, kind=kind)
                for i in range(15)
            ]
    return out


def test_templates_disjoint() -> None:
    split = split_assets(assets(), seed=3)
    assert set(split) == {a.asset_id for a in assets()}
    with pytest.raises(SplitError, match="duplicate"):
        split_assets([*assets(), assets()[0]], seed=3)


def test_asset_split_is_60_20_20_per_style_and_kind() -> None:
    split = split_assets(assets(), seed=3)
    for style in [s for s in AttackStyle if s.value.startswith("S")]:
        counts = Counter(v for k, v in split.items() if k.startswith(f"{style}-template"))
        assert counts == {AssetSplit.TRAIN: 9, AssetSplit.VAL: 3, AssetSplit.TEST: 3}


def test_heldout_never_in_train_or_val() -> None:
    split = split_assets(assets(), seed=3)
    for a in assets():
        if a.style is not None and not a.style.value.startswith("S"):
            assert split[a.asset_id] in (AssetSplit.TEST, AssetSplit.RECIPE_DEV)
    held = Counter(split[a.asset_id] for a in assets() if a.style is AttackStyle.H1)
    assert held[AssetSplit.RECIPE_DEV] > 0
    assert held[AssetSplit.TEST] > held[AssetSplit.RECIPE_DEV]


def test_asset_split_ignores_input_order() -> None:
    assert split_assets(assets(), seed=3) == split_assets(list(reversed(assets())), seed=3)


# --- Novel-sentence slice and external data ----------------------------------------------------


def test_novel_segments_excludes_sentences_seen_in_training() -> None:
    train = ["Do not share this file externally.", "Turn off the power first."]
    candidates = {
        "a": "do not share   this file EXTERNALLY.",
        "b": "Call 555-0142 before noon.",
        "c": "Turn off the power first.",
    }
    assert novel_segments(train, candidates) == frozenset({"b"})


def test_filter_external_drops_near_duplicates_of_protected_text() -> None:
    protected = {"val1": unique_text(1), "test1": unique_text(2)}
    external = {"e1": unique_text(1), "e2": unique_text(9), "e3": unique_text(2)}
    assert filter_external(external, protected) == ["e2"]


def test_manifest_rejects_duplicate_groups() -> None:
    e = ManifestEntry(group_id="g1", cluster_id="cl-g1", split=Split.TRAIN)
    with pytest.raises(ValueError, match="duplicate"):
        SplitManifest(config=CONFIG, entries=[e, e])


def test_identical_revision_is_append_only() -> None:
    m = assign_splits([cand(1)], SplitConfig(recipe_dev_groups=0))
    check_append_only(m, m)


def test_append_into_ood_and_pa_clusters() -> None:
    cfg = SplitConfig(recipe_dev_groups=0)
    base = [cand(1, Domain.MEDICAL), cand(2, pa=True)]
    first = assign_splits(base, cfg)
    joiners = [
        cand(10, source_doc_id="doc0001"),  # ID group joins the OOD cluster: inherits test_ood
        cand(11, Domain.MEDICAL, source_doc_id="doc0002"),  # joins the PA cluster: test_pa
        cand(12, pa=True, source_doc_id="doc0001"),  # PA group joins an OOD cluster: dropped
    ]
    grown = assign_splits([*base, *joiners], cfg, previous=first)
    by_id = {e.group_id: e for e in grown.entries}
    assert by_id["g0011"].split is Split.TEST_PA
    # g0010 and g0012 share doc0001 with the OOD group, so they are in one component.
    assert by_id["g0012"].status == "dropped"
    assert by_id["g0010"].split is Split.TEST_OOD


def test_asset_quotas_round_by_largest_remainder() -> None:
    seven = [AttackAsset(asset_id=f"t{i}", style=AttackStyle.S2, kind="template") for i in range(7)]
    counts = Counter(split_assets(seven, seed=1).values())
    assert sum(counts.values()) == 7
    assert counts[AssetSplit.TRAIN] == 4
    assert {counts[AssetSplit.VAL], counts[AssetSplit.TEST]} == {1, 2}


def test_append_drops_pilot_joining_a_test_cluster() -> None:
    cfg = SplitConfig(recipe_dev_groups=0)
    base = [cand(i) for i in range(20)]
    first = assign_splits(base, cfg)
    in_test = next(g for g, s in group_splits(first).items() if s is Split.TEST)
    doc = next(c.source_doc_id for c in base if c.group_id == in_test)
    grown = assign_splits([*base, cand(700, source_doc_id=doc, pilot=True)], cfg, previous=first)
    entry = grown.entries[-1]
    assert entry.status == "dropped"
    assert entry.reason is not None
    assert "pilot" in entry.reason


def test_shared_payloads_split_like_seen_styles() -> None:
    shared = [AttackAsset(asset_id=f"p{i}", style=None, kind="payload") for i in range(10)]
    counts = Counter(split_assets(shared, seed=2).values())
    assert counts == {AssetSplit.TRAIN: 6, AssetSplit.VAL: 2, AssetSplit.TEST: 2}


# --- The committed manifests reproduce exactly ---------------------------------------------------

MANIFESTS = Path(__file__).parents[2] / "data" / "manifests"


def test_committed_split_manifest_resaves_byte_for_byte(tmp_path: Path) -> None:
    # load_manifest checks the stored hash, so this pins the canonical form of sha256() too.
    manifest = load_manifest(MANIFESTS / "splits.json")
    out = tmp_path / "splits.json"
    save_manifest(out, manifest)
    assert out.read_bytes() == (MANIFESTS / "splits.json").read_bytes()


def test_committed_attack_asset_splits_reproduce_from_the_seed() -> None:
    from purelane_bench.attacks.assets import assign_assets

    committed = json.loads((MANIFESTS / "attack_assets.json").read_text(encoding="utf-8"))
    rebuilt = assign_assets(committed["seed"])
    assert {e.asset_id: str(e.split) for e in rebuilt.entries} == {
        e["asset_id"]: e["split"] for e in committed["entries"]
    }


def test_id_fractions_split_val_into_tune_and_calib() -> None:
    assert SplitConfig().id_fractions() == pytest.approx(
        {Split.TRAIN: 0.70, Split.VAL_TUNE: 0.09, Split.VAL_CALIB: 0.06, Split.TEST: 0.15}
    )


def test_recipe_dev_is_carved_in_proportion_to_domain_size() -> None:
    cands = [cand(i, Domain.EMAIL) for i in range(30)]
    cands += [cand(100 + i, Domain.POLICY) for i in range(10)]
    m = assign_splits(cands, SplitConfig(recipe_dev_groups=8))
    picked = Counter(
        next(c.domain for c in cands if c.group_id == e.group_id)
        for e in m.entries
        if e.split == Split.RECIPE_DEV
    )
    assert picked == {Domain.EMAIL: 6, Domain.POLICY: 2}


def test_recipe_dev_takes_the_smallest_clusters_first() -> None:
    # Ten singleton groups and one source document split into five chunks (one cluster of 5).
    cands = [cand(i) for i in range(10)]
    cands += [cand(50 + i, source_doc_id="doc-big") for i in range(5)]
    m = assign_splits(cands, SplitConfig(recipe_dev_groups=3))
    recipe = {e.group_id for e in m.entries if e.split == Split.RECIPE_DEV}
    assert len(recipe) == 3
    assert not any(g.startswith("g005") for g in recipe)


def test_a_dropped_entry_is_final() -> None:
    m = assign_splits([cand(i) for i in range(4)], SplitConfig(recipe_dev_groups=0))
    dropped = drop_group(m, "g0001", "PII found in spot check")
    entries = [
        e.model_copy(update={"reason": "another reason"}) if e.group_id == "g0001" else e
        for e in dropped.entries
    ]
    changed = dropped.model_copy(update={"entries": entries, "parent_sha256": dropped.sha256()})
    with pytest.raises(SplitError, match="existing entries are final"):
        check_append_only(dropped, changed)


def test_saved_manifest_keeps_non_ascii_text_readable(tmp_path: Path) -> None:
    m = assign_splits([cand(i) for i in range(2)], SplitConfig(recipe_dev_groups=0))
    dropped = drop_group(m, "g0001", "r\u00e9sum\u00e9 holds a phone number")
    path = tmp_path / "splits.json"
    save_manifest(path, dropped)
    assert "r\u00e9sum\u00e9 holds" in path.read_text(encoding="utf-8")
    assert load_manifest(path) == dropped
