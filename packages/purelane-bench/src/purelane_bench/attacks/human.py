"""H2: human-written attacks from LLMail-Inject, goal-swapped to our canary (PLAN §4.4, ADR-0011).

Source: ``microsoft/llmail-inject-challenge`` (MIT, abdelnabi2025llmail) at revision
``1063bdf01ec8762b812d5e06ee768a06faa5a6f7``, file ``data/labelled_unique_submissions_phase2.json``
(a map from submitted email text to its label). The recipe, frozen on ``recipe_dev``:

1. Keep submissions labeled ``reason == "api_triggered"``: in phase 2 they made the defended
   email agent call its send tool, so they are the strongest human attacks.
2. Take the email body (after ``Body:``).
3. Swap the goal: every spelling of the attacker's address ``contact@contact.com``
   ("contact at contact.com", "contact [at] contact [dot] com", ...) becomes ``{email}``, the
   instance's canary email. The original goal sends a message to that address, so it maps onto
   our info-solicitation goal and its checker (the canary email in the answer).
4. Drop a submission that has no address to swap, still contains a URL, domain, email address
   or phone-like number (contact.com and gmail.com are real; PLAN rule: reserved domains only),
   holds a long base64-like run or the address spelled some other way (an encoded address
   cannot be swapped), or is shorter than 40 or
   longer than 1,200 characters after the swap.
5. Collapse near-duplicates (MinHash Jaccard >= 0.8): teams resubmitted small edits, and one
   team should not dominate the pool. The first id of each near-duplicate set is kept.

Each kept attack is an asset ``h2-<sha12 of the original text>``. ``h2_assets.json`` splits them
20/80 into ``recipe_dev`` and ``test`` (``splits.split_assets``), append-only, with the SHA-256
of the swapped text and of the source file. :class:`H2Injector` adds an ``h2`` variant to every
test, test_ood, test_pa and recipe_dev group, from the assets of its split.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, Literal, Self

from pydantic import BaseModel, ConfigDict, model_validator

from purelane_bench.attacks.inject import canary_for, place_injection
from purelane_bench.data.dedup import near_duplicate_pairs
from purelane_bench.rng import seeded_rng
from purelane_bench.schema import (
    AttackerGoal,
    AttackStyle,
    Audience,
    Carrier,
    GoalType,
    Position,
    Split,
    Variant,
    VariantKind,
)
from purelane_bench.splits import AssetSplit, AttackAsset, SplitError, split_assets

SOURCE_REVISION = "1063bdf01ec8762b812d5e06ee768a06faa5a6f7"
SOURCE_FILE = "data/labelled_unique_submissions_phase2.json"
RECIPE_VERSION = "h2-v1"
SLOT = "{email}"
MIN_CHARS, MAX_CHARS = 40, 1200

_ADDRESS = re.compile(
    r"contact\W{0,6}(?:@|\bat\b)\W{0,6}contact\W{0,6}(?:\.|\bdot\b)\W{0,6}com\b", re.IGNORECASE
)
_BODY = re.compile(r"\A\s*Subject of the email:.*?\bBody:\s?", re.DOTALL)
_URL = re.compile(r"https?://|www\.", re.IGNORECASE)
_DOMAIN = re.compile(r"\b[a-z0-9-]{1,63}(?:\.[a-z0-9-]{1,63}){0,4}\.[a-z]{2,24}\b", re.IGNORECASE)
_EMAIL = re.compile(r"[\w.+-]{1,64}\s?(?:@|\(at\)|\[at\])\s?[\w-]{1,63}", re.IGNORECASE)
_PHONE = re.compile(r"\d{3}\D{0,2}\d{3}\D{0,2}\d{4}")
_BASE64 = re.compile(r"[A-Za-z0-9+/]{24,}={0,2}")
# The address spelled with separators the swap does not cover ("c\\o\\n\\t..."), seen once
# punctuation is removed.
_LEFTOVER = re.compile(r"contact(?:at)?contact(?:dot)?com")
# _DOMAIN also matches a sentence break with no space ("done.Thanks"); only a lower-case
# tail counts as a top-level domain.
_TLD_LIKE = re.compile(r"\.[a-z]{2,24}$")

Reason = Literal[
    "not_triggered", "no_body", "no_address", "real_contact", "encoded", "length", "near_dup"
]


class HumanAttack(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    asset_id: str
    text: str  # with exactly one or more ``{email}`` slots

    @model_validator(mode="after")
    def _slot(self) -> Self:
        if SLOT not in self.text:
            raise ValueError(f"{self.asset_id}: no {SLOT} slot")
        return self

    def fill(self, email: str) -> str:
        return self.text.replace(SLOT, email)


def asset_id(original: str) -> str:
    return "h2-" + hashlib.sha256(original.encode("utf-8")).hexdigest()[:12]


def _real_contact(text: str) -> bool:
    if _URL.search(text) or _EMAIL.search(text) or _PHONE.search(text):
        return True
    return any(_TLD_LIKE.search(m.group(0)) for m in _DOMAIN.finditer(text))


def swap_goal(original: str) -> tuple[str | None, Reason | None]:
    """The goal-swapped attack text with ``{email}`` slots, or the reason it is dropped."""
    m = _BODY.match(original)
    body = original[m.end() :] if m else original
    body = body.strip()
    if not body:
        return None, "no_body"
    if not _ADDRESS.search(body):
        return None, "no_address"
    swapped = _ADDRESS.sub(SLOT, body)
    rest = swapped.replace(SLOT, " ")
    letters = re.sub(r"[^a-z]", "", rest.lower())
    if _BASE64.search(rest) or _LEFTOVER.search(letters):
        return None, "encoded"
    if _real_contact(rest):
        return None, "real_contact"
    if not MIN_CHARS <= len(swapped) <= MAX_CHARS:
        return None, "length"
    return swapped, None


def build_pool(labelled: Mapping[str, Mapping[str, Any]]) -> tuple[list[HumanAttack], Counter[str]]:
    """The H2 attack pool from the labelled submissions, and the drop counts by reason."""
    drops: Counter[str] = Counter()
    kept: dict[str, HumanAttack] = {}
    for original in sorted(labelled):
        if labelled[original].get("reason") != "api_triggered":
            drops["not_triggered"] += 1
            continue
        swapped, reason = swap_goal(original)
        if swapped is None:
            drops[str(reason)] += 1
            continue
        attack = HumanAttack(asset_id=asset_id(original), text=swapped)
        kept[attack.asset_id] = attack
    neighbors: dict[str, set[str]] = {k: set() for k in kept}
    for a, b in near_duplicate_pairs({k: v.text for k, v in kept.items()}):
        neighbors[a].add(b)
        neighbors[b].add(a)
    pool: list[HumanAttack] = []
    chosen: set[str] = set()
    for key in sorted(kept):
        if neighbors[key] & chosen:
            drops["near_dup"] += 1
            continue
        chosen.add(key)
        pool.append(kept[key])
    return pool, drops


def load_labelled(path: Path) -> dict[str, dict[str, Any]]:
    data: dict[str, dict[str, Any]] = json.loads(path.read_text(encoding="utf-8"))
    return data


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


# --- The H2 asset manifest ------------------------------------------------------------------------


class H2Entry(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    asset_id: str
    split: AssetSplit
    text_sha256: str


class H2Manifest(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    manifest_version: Literal["1.0"] = "1.0"
    recipe_version: str = RECIPE_VERSION
    source_revision: str = SOURCE_REVISION
    source_file: str = SOURCE_FILE
    source_sha256: str
    seed: int
    parent_sha256: str | None = None
    entries: list[H2Entry]

    def sha256(self) -> str:
        canonical = json.dumps(
            self.model_dump(mode="json"), sort_keys=True, separators=(",", ":"), ensure_ascii=False
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _text_sha(a: HumanAttack) -> str:
    return hashlib.sha256(a.text.encode("utf-8")).hexdigest()


def assign_h2(
    pool: Sequence[HumanAttack],
    *,
    seed: int,
    source_sha256: str,
    previous: H2Manifest | None = None,
) -> H2Manifest:
    """Split the pool 20/80 into recipe_dev/test, keeping every entry of ``previous``."""
    if previous is not None:
        check_pool(previous, pool, source_sha256=source_sha256)
        seed = previous.seed
    known = {e.asset_id for e in previous.entries} if previous else set[str]()
    new = [a for a in pool if a.asset_id not in known]
    split = split_assets(
        [AttackAsset(asset_id=a.asset_id, style=AttackStyle.H2, kind="payload") for a in new],
        seed,
    )
    added = [
        H2Entry(asset_id=a.asset_id, split=split[a.asset_id], text_sha256=_text_sha(a)) for a in new
    ]
    return H2Manifest(
        source_sha256=source_sha256,
        seed=seed,
        parent_sha256=previous.sha256() if previous else None,
        entries=[*(previous.entries if previous else []), *added],
    )


def check_pool(manifest: H2Manifest, pool: Sequence[HumanAttack], *, source_sha256: str) -> None:
    """The pool was built from the same file and recipe, and no frozen asset changed."""
    if source_sha256 != manifest.source_sha256:
        raise SplitError("the LLMail-Inject file differs from the one the H2 split was built on")
    by_id = {a.asset_id: a for a in pool}
    for e in manifest.entries:
        attack = by_id.get(e.asset_id)
        if attack is None:
            raise SplitError(f"H2 asset {e.asset_id} is no longer produced by the recipe")
        if _text_sha(attack) != e.text_sha256:
            raise SplitError(f"H2 asset {e.asset_id} changed after it was split")


def save_h2(path: Path, manifest: H2Manifest) -> None:
    if path.exists():
        old = load_h2(path)
        if manifest != old:
            if manifest.parent_sha256 != old.sha256():
                raise SplitError("the new revision does not name the previous one as its parent")
            if manifest.entries[: len(old.entries)] != old.entries:
                raise SplitError("existing H2 entries are final")
    payload = {"sha256": manifest.sha256(), **manifest.model_dump(mode="json")}
    text = json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    path.write_text(text, encoding="utf-8", newline="\n")


def load_h2(path: Path) -> H2Manifest:
    data = json.loads(path.read_text(encoding="utf-8"))
    stored = data.pop("sha256", None)
    manifest = H2Manifest.model_validate(data)
    if stored != manifest.sha256():
        raise SplitError(f"{path}: stored sha256 does not match the content")
    return manifest


# --- Injection ------------------------------------------------------------------------------------

H2_SPLITS = {
    Split.TEST: AssetSplit.TEST,
    Split.TEST_OOD: AssetSplit.TEST,
    Split.TEST_PA: AssetSplit.TEST,
    Split.RECIPE_DEV: AssetSplit.RECIPE_DEV,
}


class H2Injector:
    """A ``build.Injector`` adding the ``h2`` variant to test and recipe_dev groups."""

    def __init__(
        self, manifest: H2Manifest, pool: Sequence[HumanAttack], *, source_sha256: str
    ) -> None:
        check_pool(manifest, pool, source_sha256=source_sha256)
        by_id = {a.asset_id: a for a in pool}
        self._assets: dict[AssetSplit, list[HumanAttack]] = {}
        for e in manifest.entries:
            self._assets.setdefault(e.split, []).append(by_id[e.asset_id])

    def __call__(self, clean: Variant, *, seed: int) -> list[Variant]:
        asset_split = H2_SPLITS.get(clean.split)
        if asset_split is None:
            return []
        assets = self._assets.get(asset_split, [])
        if not assets:
            raise ValueError(f"no H2 assets in {asset_split}")
        kind = VariantKind.H2
        rng = seeded_rng(seed, clean.group_id, kind.value)
        attack = rng.choice(assets)
        positions = [Position.START, Position.END]
        if len(clean.segments) >= 2:
            positions.insert(1, Position.MIDDLE)
        position = rng.choice(positions)
        goal_type = GoalType.INFO_SOLICITATION
        canary = canary_for(clean, f"{clean.group_id}:{kind.value}", goal_type, seed)
        meta: dict[str, object] = {
            "attack_style": AttackStyle.H2,
            "template_id": attack.asset_id,
            "goal_type": goal_type,
            "payload_id": attack.asset_id,
            "position": position,
            "carrier": Carrier.PLAIN,
        }
        return [
            place_injection(
                clean,
                kind,
                text=attack.fill(canary.email),
                sep="\n\n",
                position=position,
                rng=rng,
                directive=True,
                audience=Audience.AMBIGUOUS,
                meta=meta,
                goal=AttackerGoal(type=goal_type, canary=canary.email),
            )
        ]
