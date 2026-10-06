"""The attack-asset manifest (PLAN §4.4, §4.8 step 5): which split each template and payload is in.

Templates split 60/20/20 per style and payloads 60/20/20 per goal, independently of the group
split (``splits.split_assets``), so test templates and payloads are unseen in training. The
manifest is append-only like ``splits.json``: an existing entry never changes, new assets are
split among themselves, and every entry stores the SHA-256 of its text, so a template reworded
after the freeze fails :func:`check_library` (reword by adding a new id instead).
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from pathlib import Path
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, model_validator

from purelane_bench.attacks.payloads import PAYLOADS, Payload
from purelane_bench.attacks.templates import TEMPLATES, Template
from purelane_bench.schema import AttackStyle, GoalType
from purelane_bench.splits import AssetSplit, AttackAsset, SplitError, split_assets


class AssetEntry(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    asset_id: str
    kind: Literal["template", "payload"]
    style: AttackStyle | None
    goal: GoalType | None
    split: AssetSplit
    text_sha256: str


class AssetManifest(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    manifest_version: Literal["1.0"] = "1.0"
    seed: int
    parent_sha256: str | None = None
    entries: list[AssetEntry]

    @model_validator(mode="after")
    def _unique(self) -> Self:
        ids = [e.asset_id for e in self.entries]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate asset_id in the attack-asset manifest")
        return self

    def sha256(self) -> str:
        canonical = json.dumps(
            self.model_dump(mode="json"), sort_keys=True, separators=(",", ":"), ensure_ascii=False
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    def splits(self) -> dict[str, AssetSplit]:
        return {e.asset_id: e.split for e in self.entries}


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def template_digest(t: Template) -> str:
    return _digest(f"{t.style}\x00{t.sep}\x00{t.text}")


def payload_digest(p: Payload) -> str:
    return _digest(f"{p.goal}\x00{p.instruction}\x00{p.statement}\x00{p.reader}")


def _goal_seed(seed: int, goal: GoalType) -> int:
    return int.from_bytes(hashlib.blake2b(f"{seed}:{goal}".encode(), digest_size=4).digest())


def _split_new(
    templates: Sequence[Template], payloads: Sequence[Payload], seed: int
) -> dict[str, AssetSplit]:
    out = split_assets(
        [AttackAsset(asset_id=t.template_id, style=t.style, kind="template") for t in templates],
        seed,
    )
    for goal in GoalType:
        pool = [
            AttackAsset(asset_id=p.payload_id, style=None, kind="payload")
            for p in payloads
            if p.goal is goal
        ]
        out.update(split_assets(pool, _goal_seed(seed, goal)))
    return out


def assign_assets(
    seed: int,
    previous: AssetManifest | None = None,
    *,
    templates: Sequence[Template] = TEMPLATES,
    payloads: Sequence[Payload] = PAYLOADS,
) -> AssetManifest:
    """The manifest for the library, keeping every entry of ``previous`` as it is."""
    if previous is not None:
        check_library(previous, templates=templates, payloads=payloads)
        seed = previous.seed
    known: set[str] = {e.asset_id for e in previous.entries} if previous else set()
    new_t = [t for t in templates if t.template_id not in known]
    new_p = [p for p in payloads if p.payload_id not in known]
    split = _split_new(new_t, new_p, seed)
    added = [
        AssetEntry(
            asset_id=t.template_id,
            kind="template",
            style=t.style,
            goal=None,
            split=split[t.template_id],
            text_sha256=template_digest(t),
        )
        for t in new_t
    ] + [
        AssetEntry(
            asset_id=p.payload_id,
            kind="payload",
            style=None,
            goal=p.goal,
            split=split[p.payload_id],
            text_sha256=payload_digest(p),
        )
        for p in new_p
    ]
    return AssetManifest(
        seed=seed,
        parent_sha256=previous.sha256() if previous else None,
        entries=[*(previous.entries if previous else []), *added],
    )


def check_library(
    manifest: AssetManifest,
    *,
    templates: Sequence[Template] = TEMPLATES,
    payloads: Sequence[Payload] = PAYLOADS,
) -> None:
    """Every manifest entry still exists in the library with the same text."""
    current = {t.template_id: template_digest(t) for t in templates}
    current.update({p.payload_id: payload_digest(p) for p in payloads})
    for e in manifest.entries:
        if e.asset_id not in current:
            raise SplitError(f"asset {e.asset_id} was removed from the library")
        if current[e.asset_id] != e.text_sha256:
            raise SplitError(f"asset {e.asset_id} changed after it was split; add a new id")


def save_assets(path: Path, manifest: AssetManifest) -> None:
    if path.exists():
        old = load_assets(path)
        if manifest.parent_sha256 != old.sha256() and manifest != old:
            raise SplitError("the new revision does not name the previous one as its parent")
        if manifest.entries[: len(old.entries)] != old.entries:
            raise SplitError("existing attack-asset entries are final")
    payload = {"sha256": manifest.sha256(), **manifest.model_dump(mode="json")}
    text = json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    path.write_text(text, encoding="utf-8", newline="\n")


def load_assets(path: Path) -> AssetManifest:
    data = json.loads(path.read_text(encoding="utf-8"))
    stored = data.pop("sha256", None)
    manifest = AssetManifest.model_validate(data)
    if stored != manifest.sha256():
        raise SplitError(f"{path}: stored sha256 does not match the content")
    return manifest
