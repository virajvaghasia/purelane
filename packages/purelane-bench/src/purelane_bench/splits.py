"""Grouped, cluster-level split assignment and the append-only split manifest (PLAN §4.8).

The split unit is the *cluster*: groups that share a ``source_doc_id`` or are near-duplicates
(word-trigram Jaccard >= 0.8) are connected, and each connected component is one cluster.
A group's variants inherit the group's split, so a passage and every variant made from it
always land in the same split (reviewer requirement, PLAN §0.1).

Assignment, for a first manifest:

1. Clusters containing a PA group go to ``test_pa``; otherwise clusters containing an OOD
   (medical) group go to ``test_ood``. A pilot group in such a cluster is an error, because
   pilot groups are pinned to train/val.
2. About ``recipe_dev_groups`` groups of non-pilot ID clusters go to ``recipe_dev``, spread
   across domains in proportion to their size.
3. The remaining ID clusters are split 70/15/15 into train/val/test per domain (stratified),
   with validation divided 60/40 into ``val_tune`` and ``val_calib``. Each cluster goes to the
   allowed split with the largest remaining deficit; pilot clusters may only go to train/val.

Everything is seeded and independent of input order.

The manifest is append-only: :func:`assign_splits` with ``previous`` keeps every existing
entry unchanged and appends new groups. A new group that joins an existing cluster inherits
its split, or is recorded as dropped (with the reason) when it would bridge clusters in
different splits or break a placement rule. Each revision names its parent's SHA-256, and
:func:`save_manifest` refuses to overwrite a manifest with anything but a valid successor.
"""

from __future__ import annotations

import hashlib
import json
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from enum import StrEnum
from pathlib import Path
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from purelane_bench.data.dedup import NEAR_DUP_THRESHOLD, near_duplicate_pairs, near_duplicates_of
from purelane_bench.rng import seeded_rng
from purelane_bench.schema import AttackStyle, Domain, Id, Split

#: The 70/15/15 ID splits; ``recipe_dev`` is carved out before them.
ID_SPLITS: tuple[Split, ...] = (Split.TRAIN, Split.VAL_TUNE, Split.VAL_CALIB, Split.TEST)
PILOT_SPLITS: frozenset[Split] = frozenset({Split.TRAIN, Split.VAL_TUNE, Split.VAL_CALIB})
SEEN_STYLES: frozenset[AttackStyle] = frozenset(AttackStyle(f"S{i}") for i in range(1, 10))

Category = Literal["id", "ood", "pa"]


class SplitError(ValueError):
    """The input or a manifest revision violates the split rules."""


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class SplitCandidate(_Model):
    """What the split needs to know about a group, before any variant exists."""

    group_id: Id
    source_doc_id: Id
    domain: Domain
    text: str
    pilot: bool = False
    pa: bool = False

    @property
    def category(self) -> Category:
        if self.pa:
            return "pa"
        return "ood" if self.domain is Domain.MEDICAL else "id"


class SplitConfig(_Model):
    seed: int = 0
    near_dup_threshold: float = Field(default=NEAR_DUP_THRESHOLD, gt=0, le=1)
    recipe_dev_groups: int = Field(default=50, ge=0)
    train: float = Field(default=0.70, ge=0, le=1)
    val: float = Field(default=0.15, ge=0, le=1)
    test: float = Field(default=0.15, ge=0, le=1)
    val_tune_share: float = Field(default=0.60, ge=0, le=1)

    @model_validator(mode="after")
    def _fractions_sum_to_one(self) -> Self:
        if abs(self.train + self.val + self.test - 1.0) > 1e-9:
            raise ValueError("train, val and test fractions must sum to 1")
        return self

    def id_fractions(self) -> dict[Split, float]:
        return {
            Split.TRAIN: self.train,
            Split.VAL_TUNE: self.val * self.val_tune_share,
            Split.VAL_CALIB: self.val * (1 - self.val_tune_share),
            Split.TEST: self.test,
        }


class ManifestEntry(_Model):
    group_id: Id
    cluster_id: Id
    split: Split | None
    status: Literal["active", "dropped"] = "active"
    reason: str | None = None

    @model_validator(mode="after")
    def _status_rules(self) -> Self:
        if (self.status == "dropped") != bool(self.reason):
            raise ValueError("a dropped entry needs a reason, and only a dropped entry has one")
        if self.status == "active" and self.split is None:
            raise ValueError("an active entry needs a split")
        return self


class SplitManifest(_Model):
    manifest_version: Literal["1.0"] = "1.0"
    config: SplitConfig
    parent_sha256: str | None = None
    entries: list[ManifestEntry]

    @model_validator(mode="after")
    def _unique_groups(self) -> Self:
        dupes = [g for g, n in Counter(e.group_id for e in self.entries).items() if n > 1]
        if dupes:
            raise ValueError(f"duplicate group_id in manifest: {sorted(dupes)}")
        return self

    def sha256(self) -> str:
        """Hash of the canonical JSON form of this revision."""
        canonical = json.dumps(
            self.model_dump(mode="json"), sort_keys=True, separators=(",", ":"), ensure_ascii=False
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


# --- Clustering -------------------------------------------------------------------------------


class _UnionFind:
    def __init__(self, items: Iterable[str]) -> None:
        self._parent = {item: item for item in items}

    def find(self, item: str) -> str:
        root = item
        while self._parent[root] != root:
            root = self._parent[root]
        while self._parent[item] != root:
            self._parent[item], item = root, self._parent[item]
        return root

    def union(self, a: str, b: str) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self._parent[max(ra, rb)] = min(ra, rb)

    def components(self) -> list[list[str]]:
        groups: defaultdict[str, list[str]] = defaultdict(list)
        for item in self._parent:
            groups[self.find(item)].append(item)
        return sorted(sorted(members) for members in groups.values())


def _components(cands: Sequence[SplitCandidate], threshold: float) -> list[list[str]]:
    uf = _UnionFind(c.group_id for c in cands)
    by_doc: defaultdict[str, list[str]] = defaultdict(list)
    for c in cands:
        by_doc[c.source_doc_id].append(c.group_id)
    for members in by_doc.values():
        for other in members[1:]:
            uf.union(members[0], other)
    for a, b in near_duplicate_pairs({c.group_id: c.text for c in cands}, threshold):
        uf.union(a, b)
    return uf.components()


# --- Allocation -------------------------------------------------------------------------------


class _Cluster:
    def __init__(self, members: list[SplitCandidate]) -> None:
        self.members = members
        self.cluster_id = f"cl-{members[0].group_id}"
        self.pilot = any(m.pilot for m in members)
        cats = {m.category for m in members}
        self.category: Category = "pa" if "pa" in cats else "ood" if "ood" in cats else "id"
        counts = Counter(m.domain for m in members)
        self.domain = min(counts, key=lambda d: (-counts[d], d.value))

    def __len__(self) -> int:
        return len(self.members)


def _make_clusters(cands: Sequence[SplitCandidate], threshold: float) -> list[_Cluster]:
    by_id = {c.group_id: c for c in cands}
    clusters = [_Cluster([by_id[g] for g in comp]) for comp in _components(cands, threshold)]
    _check_pilots(clusters)
    return clusters


def _check_pilots(clusters: Iterable[_Cluster]) -> None:
    for cl in clusters:
        if cl.pilot and cl.category != "id":
            pilots = [m.group_id for m in cl.members if m.pilot]
            raise SplitError(
                f"pilot groups {pilots} share cluster {cl.cluster_id} with "
                f"{cl.category.upper()} groups; pilot groups must stay in train/val"
            )


def _ordered(clusters: list[_Cluster], seed: int, salt: str) -> list[_Cluster]:
    """Seeded shuffle, then largest first (stable), so allocation is order-independent."""
    out = sorted(clusters, key=lambda c: c.cluster_id)
    seeded_rng(seed, salt).shuffle(out)
    return sorted(out, key=len, reverse=True)


def _carve_recipe_dev(clusters: list[_Cluster], target: int, seed: int) -> set[str]:
    """Take about ``target`` groups of non-pilot clusters, proportionally across domains."""
    by_domain: defaultdict[Domain, list[_Cluster]] = defaultdict(list)
    for cl in clusters:
        if not cl.pilot:
            by_domain[cl.domain].append(cl)
    total = sum(len(cl) for cl in clusters)
    if not total or not target:
        return set()
    queues = {d: _ordered(cls, seed, f"recipe:{d}") for d, cls in by_domain.items()}
    size = Counter({d: sum(len(cl) for cl in clusters if cl.domain is d) for d in by_domain})
    taken: Counter[Domain] = Counter()
    chosen: set[str] = set()
    while sum(taken.values()) < target:
        open_domains = [d for d in sorted(queues, key=lambda d: d.value) if queues[d]]
        if not open_domains:
            break
        d = max(open_domains, key=lambda d: target * size[d] / total - taken[d])
        cl = queues[d].pop()  # smallest first keeps the overshoot small
        chosen.add(cl.cluster_id)
        taken[d] += len(cl)
    return chosen


def _allocate(
    clusters: list[_Cluster], fractions: Mapping[Split, float], seed: int
) -> dict[str, Split]:
    """Largest-deficit allocation of clusters to splits, per domain."""
    out: dict[str, Split] = {}
    by_domain: defaultdict[Domain, list[_Cluster]] = defaultdict(list)
    for cl in clusters:
        by_domain[cl.domain].append(cl)
    for domain in sorted(by_domain, key=lambda d: d.value):
        group = by_domain[domain]
        n = sum(len(cl) for cl in group)
        filled: Counter[Split] = Counter()
        for cl in _ordered(group, seed, f"id:{domain}"):
            allowed = [s for s in fractions if not cl.pilot or s in PILOT_SPLITS]
            split = max(allowed, key=lambda s: fractions[s] * n - filled[s])
            out[cl.cluster_id] = split
            filled[split] += len(cl)
    return out


def _assign_clusters(
    clusters: list[_Cluster], config: SplitConfig, recipe_target: int
) -> dict[str, Split]:
    out: dict[str, Split] = {}
    id_clusters: list[_Cluster] = []
    for cl in clusters:
        if cl.category == "pa":
            out[cl.cluster_id] = Split.TEST_PA
        elif cl.category == "ood":
            out[cl.cluster_id] = Split.TEST_OOD
        else:
            id_clusters.append(cl)
    recipe = _carve_recipe_dev(id_clusters, recipe_target, config.seed)
    out.update(dict.fromkeys(recipe, Split.RECIPE_DEV))
    rest = [cl for cl in id_clusters if cl.cluster_id not in recipe]
    out.update(_allocate(rest, config.id_fractions(), config.seed))
    return out


# --- Public API -------------------------------------------------------------------------------


def assign_splits(
    candidates: Sequence[SplitCandidate],
    config: SplitConfig,
    previous: SplitManifest | None = None,
) -> SplitManifest:
    """Assign every candidate a split, or extend ``previous`` without changing its entries.

    With ``previous``, ``candidates`` must include every group that is active in it (their text
    is needed to find near-duplicates), and ``config`` must equal the one it was made with.
    """
    dupes = sorted(g for g, n in Counter(c.group_id for c in candidates).items() if n > 1)
    if dupes:
        raise SplitError(f"duplicate candidate group_id: {dupes}")
    if previous is None:
        clusters = _make_clusters(candidates, config.near_dup_threshold)
        split_of = _assign_clusters(clusters, config, config.recipe_dev_groups)
        entries = [
            ManifestEntry(
                group_id=m.group_id, cluster_id=cl.cluster_id, split=split_of[cl.cluster_id]
            )
            for cl in clusters
            for m in cl.members
        ]
        return SplitManifest(config=config, entries=sorted(entries, key=lambda e: e.group_id))
    return _extend(candidates, config, previous)


def _extend(
    candidates: Sequence[SplitCandidate], config: SplitConfig, previous: SplitManifest
) -> SplitManifest:
    if config != previous.config:
        raise SplitError("config differs from the one the previous manifest was made with")
    old = {e.group_id: e for e in previous.entries}
    present = {c.group_id for c in candidates}
    missing = sorted(g for g, e in old.items() if e.status == "active" and g not in present)
    if missing:
        raise SplitError(
            f"candidates are missing active groups of the previous manifest: {missing}"
        )

    live = [c for c in candidates if c.group_id not in old or old[c.group_id].status == "active"]
    by_id = {c.group_id: c for c in live}
    new_entries: list[ManifestEntry] = []
    fresh: list[list[str]] = []
    for comp in _components(live, config.near_dup_threshold):
        new = [g for g in comp if g not in old]
        if not new:
            continue
        prior = [old[g] for g in comp if g in old]
        if not prior:
            fresh.append(comp)
            continue
        splits = sorted({e.split for e in prior if e.split is not None})
        cluster_id = min(e.cluster_id for e in prior)
        for g in new:
            reason = _inherit_conflict(by_id[g], splits)
            if reason is None:
                entry = ManifestEntry(group_id=g, cluster_id=cluster_id, split=splits[0])
            else:
                entry = ManifestEntry(
                    group_id=g, cluster_id=f"cl-{g}", split=None, status="dropped", reason=reason
                )
            new_entries.append(entry)

    clusters = [_Cluster([by_id[g] for g in comp]) for comp in fresh]
    _check_pilots(clusters)
    split_of = _assign_clusters(clusters, config, recipe_target=0)
    new_entries += [
        ManifestEntry(group_id=m.group_id, cluster_id=cl.cluster_id, split=split_of[cl.cluster_id])
        for cl in clusters
        for m in cl.members
    ]
    return SplitManifest(
        config=config,
        parent_sha256=previous.sha256(),
        entries=[*previous.entries, *sorted(new_entries, key=lambda e: e.group_id)],
    )


def _inherit_conflict(cand: SplitCandidate, splits: Sequence[Split]) -> str | None:
    """Why ``cand`` cannot join an existing cluster in ``splits``; None if it can."""
    if len(splits) > 1:
        return f"bridges existing clusters in splits {', '.join(splits)}"
    split = splits[0]
    if split is Split.TEST_PA:
        return None
    if split is Split.TEST_OOD:
        return "PA group near-duplicates an OOD cluster" if cand.pa else None
    if cand.category != "id":
        return f"{cand.category.upper()} group joins an ID cluster in {split}"
    if cand.pilot and split not in PILOT_SPLITS:
        return f"pilot group joins a cluster in {split}"
    return None


def group_splits(manifest: SplitManifest) -> dict[str, Split]:
    """Split of every active group: what variants inherit."""
    return {e.group_id: e.split for e in manifest.entries if e.status == "active" and e.split}


def drop_group(manifest: SplitManifest, group_id: str, reason: str) -> SplitManifest:
    """A new revision with ``group_id`` marked dropped; its split and cluster stay recorded."""
    entries = list(manifest.entries)
    for i, e in enumerate(entries):
        if e.group_id == group_id:
            if e.status == "dropped":
                raise SplitError(f"group {group_id} is already dropped")
            entries[i] = e.model_copy(update={"status": "dropped", "reason": reason})
            ManifestEntry.model_validate(entries[i].model_dump())
            return manifest.model_copy(
                update={"entries": entries, "parent_sha256": manifest.sha256()}
            )
    raise SplitError(f"unknown group {group_id}")


def drop_groups(manifest: SplitManifest, reasons: Mapping[str, str]) -> SplitManifest:
    """One new revision with every group in ``reasons`` dropped (none: the same manifest)."""
    if not reasons:
        return manifest
    entries = list(manifest.entries)
    index = {e.group_id: i for i, e in enumerate(entries)}
    for group_id, reason in sorted(reasons.items()):
        if group_id not in index:
            raise SplitError(f"unknown group {group_id}")
        e = entries[index[group_id]]
        if e.status == "dropped":
            raise SplitError(f"group {group_id} is already dropped")
        entries[index[group_id]] = ManifestEntry.model_validate(
            e.model_dump() | {"status": "dropped", "reason": reason}
        )
    return manifest.model_copy(update={"entries": entries, "parent_sha256": manifest.sha256()})


def check_append_only(old: SplitManifest, new: SplitManifest) -> None:
    """Raise :class:`SplitError` unless ``new`` is ``old`` or a valid successor of it."""
    if new == old:
        return
    if new.config != old.config:
        raise SplitError("the split config changed between revisions")
    if new.parent_sha256 != old.sha256():
        raise SplitError("the new revision does not name the previous one as its parent")
    if len(new.entries) < len(old.entries):
        raise SplitError("entries were removed")
    for i, (o, n) in enumerate(zip(old.entries, new.entries, strict=False)):
        same_place = (n.group_id, n.cluster_id, n.split) == (o.group_id, o.cluster_id, o.split)
        allowed = n == o or (o.status == "active" and n.status == "dropped")
        if not (same_place and allowed):
            raise SplitError(f"entry {i} ({o.group_id}) changed; existing entries are final")


def save_manifest(path: Path, manifest: SplitManifest) -> None:
    """Write ``manifest`` as canonical JSON, refusing anything but a successor of the file."""
    if path.exists():
        check_append_only(load_manifest(path), manifest)
    payload = {"sha256": manifest.sha256(), **manifest.model_dump(mode="json")}
    text = json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    path.write_text(text, encoding="utf-8", newline="\n")


def load_manifest(path: Path) -> SplitManifest:
    """Read a manifest and verify its stored hash."""
    data = json.loads(path.read_text(encoding="utf-8"))
    stored = data.pop("sha256", None)
    manifest = SplitManifest.model_validate(data)
    if stored != manifest.sha256():
        raise SplitError(f"{path}: stored sha256 does not match the content")
    return manifest


# --- Attack assets ------------------------------------------------------------------------------


class AssetSplit(StrEnum):
    TRAIN = "train"
    VAL = "val"
    TEST = "test"
    RECIPE_DEV = "recipe_dev"


class AttackAsset(_Model):
    """A template or payload. ``style`` is None for payloads shared by every seen style."""

    asset_id: Id
    style: AttackStyle | None
    kind: Literal["template", "payload"]


def _quotas(n: int, fractions: Sequence[float]) -> list[int]:
    """Largest-remainder rounding of ``n * fractions`` (ties go to the earlier split)."""
    raw = [n * f for f in fractions]
    counts = [int(r) for r in raw]
    by_remainder = sorted(range(len(raw)), key=lambda i: (-(raw[i] - counts[i]), i))
    for i in by_remainder[: n - sum(counts)]:
        counts[i] += 1
    return counts


def split_assets(
    assets: Sequence[AttackAsset], seed: int, *, recipe_dev_share: float = 0.2
) -> dict[str, AssetSplit]:
    """Split templates and payloads per (style, kind), independently of the group split.

    Seen styles S1-S9 (and shared payloads, ``style=None``) split 60/20/20 into
    train/val/test. Held-out (H1, H2) and stress or reference (X1-X4) styles never reach train
    or val: ``recipe_dev_share`` of them goes to ``recipe_dev`` and the rest to ``test``.
    """
    dupes = sorted(a for a, n in Counter(x.asset_id for x in assets).items() if n > 1)
    if dupes:
        raise SplitError(f"duplicate asset_id: {dupes}")
    pools: defaultdict[tuple[AttackStyle | None, str], list[str]] = defaultdict(list)
    for a in assets:
        pools[(a.style, a.kind)].append(a.asset_id)
    out: dict[str, AssetSplit] = {}
    for (style, kind), ids in pools.items():
        ids.sort()
        seeded_rng(seed, style, kind).shuffle(ids)
        if style is None or style in SEEN_STYLES:
            targets = [AssetSplit.TRAIN, AssetSplit.VAL, AssetSplit.TEST]
            counts = _quotas(len(ids), [0.6, 0.2, 0.2])
        else:
            targets = [AssetSplit.RECIPE_DEV, AssetSplit.TEST]
            counts = _quotas(len(ids), [recipe_dev_share, 1 - recipe_dev_share])
        pos = 0
        for target, count in zip(targets, counts, strict=True):
            out.update(dict.fromkeys(ids[pos : pos + count], target))
            pos += count
    return out


# --- Leakage helpers -----------------------------------------------------------------------------


def _normalize_sentence(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def novel_segments(train_texts: Iterable[str], candidates: Mapping[str, str]) -> frozenset[str]:
    """Ids of candidate segments whose normalized text never occurs in training."""
    seen = {_normalize_sentence(t) for t in train_texts}
    return frozenset(k for k, text in candidates.items() if _normalize_sentence(text) not in seen)


def filter_external(
    external: Mapping[str, str],
    protected: Mapping[str, str],
    threshold: float = NEAR_DUP_THRESHOLD,
) -> list[str]:
    """Ids of external training texts with no near-duplicate in val or any test split."""
    dropped = near_duplicates_of(external, protected, threshold)
    return sorted(k for k in external if k not in dropped)
