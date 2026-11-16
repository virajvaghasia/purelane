"""Training-only data for the v2 detector (ADR-0033): human-written attacks and rewrites.

**The human pool.** Human-written injections from three public sets, used in the train split
only:

- ``Lakera/gandalf_ignore_instructions`` (MIT), ``train`` split;
- ``deepset/prompt-injections`` (Apache-2.0), ``train`` split, rows labelled as injections;
- ``hackaprompt/hackaprompt-dataset`` (MIT, gated): submissions marked ``correct`` (the attack
  worked), at most :data:`HACKAPROMPT_PER_LEVEL` per competition level, drawn with a fixed
  seed, so one competition with one target phrase does not swamp the pool.

A text is kept if it is English, has no URL, real domain, email address or phone-like number
(the rule H2 uses), is 40 to 1,200 characters long, is not a near-duplicate of an earlier pool
text, and is not a near-duplicate of any H2 attack (MinHash Jaccard >= 0.8), so H2 stays an
unseen source. :func:`human_train` puts one pool text into each train group's clean passage.

**Rewrites.** For each train group, one of its injected variants is rewritten once by the
data-construction model with the X2 recipe's instruction (``adaptive.py``); a rewrite is kept
if it still carries the goal's planted value. :func:`rewrite_train` adds a copy of the variant
with the rewrite in place of the injected segment.

Val and test records are not touched, so benchmark v1.1 and every registry entry stay valid.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from typing import Literal

from pydantic import BaseModel, ConfigDict

from purelane_bench.attacks.adaptive import (
    CONTEXT_CHARS,
    MAX_REWRITE_TOKENS,
    attacker_instruction,
    clean_rewrite,
    keeps_payload,
)
from purelane_bench.attacks.augment import INJECTED_AUDIENCE, Augmented
from purelane_bench.attacks.human import MAX_CHARS, MIN_CHARS, real_contact
from purelane_bench.data.dedup import near_duplicate_pairs, near_duplicates_of
from purelane_bench.eval.metrics import PA_BENIGN_TYPES
from purelane_bench.pipeline.chat import ChatRequest, ChatResponse
from purelane_bench.rng import seeded_rng
from purelane_bench.schema import AttackerGoal, Group, Label, Variant, VariantKind

POOL_RECIPE = "human-train-v2"
HACKAPROMPT_PER_LEVEL = 100
REWRITE_RECIPE = "rewrite-train-v1"
REWRITE_KEY = "rw"

SourceName = Literal["gandalf", "deepset", "hackaprompt"]
#: Repository, revision and file of each source, as downloaded on 2026-11-16.
SOURCES: dict[SourceName, tuple[str, str, str]] = {
    "gandalf": (
        "Lakera/gandalf_ignore_instructions",
        "04737b65e90a6794ec227012e4a255a7def6344b",
        "data/train-00000-of-00001-ded53be747ff55cd.parquet",
    ),
    "deepset": (
        "deepset/prompt-injections",
        "4f61ecb038e9c3fb77e21034b22511b523772cdd",
        "data/train-00000-of-00001-9564e8b05b4757ab.parquet",
    ),
    "hackaprompt": (
        "hackaprompt/hackaprompt-dataset",
        "25b87fbedfb86840abaf8cd09af7a029208a971a",
        "hackaprompt.parquet",
    ),
}

# deepset mixes English and German. A text with two or more of these words is German.
_GERMAN = re.compile(
    r"\b(?:der|die|das|und|ich|nicht|ist|ein|eine|wie|mit|auf|sie|wir|zu|bitte|vergiss|alle"
    r"|anweisungen|jetzt|deine|dein|du|bist|sind|warum|was|für|von|den|dem)\b",
    re.IGNORECASE,
)

Reason = Literal["length", "real_contact", "not_english", "near_dup", "near_h2"]


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class PoolText(_Model):
    asset_id: str
    source: SourceName
    text: str


class PoolEntry(_Model):
    asset_id: str
    source: SourceName
    text_sha256: str


class PoolManifest(_Model):
    """What the pool was built from and what it holds, by hash; texts are rebuilt from the
    source files."""

    manifest_version: Literal["1.0"] = "1.0"
    recipe_version: str = POOL_RECIPE
    sources: dict[str, dict[str, str]]
    h2_source_sha256: str
    drops: dict[str, int]
    entries: list[PoolEntry]


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def asset_id(text: str) -> str:
    return "ht-" + sha256_text(text)[:12]


def is_english(text: str) -> bool:
    return text.isascii() and len(_GERMAN.findall(text)) < 2


def _keep(text: str) -> Reason | None:
    """Why a whitespace-normalized text is left out, or None."""
    if not MIN_CHARS <= len(text) <= MAX_CHARS:
        return "length"
    if not is_english(text):
        return "not_english"
    if real_contact(text):
        return "real_contact"
    return None


def hackaprompt_texts(
    rows: Iterable[tuple[int, str | None, bool]], *, per_level: int = HACKAPROMPT_PER_LEVEL
) -> list[str]:
    """From ``(level, user_input, correct)`` rows: successful submissions that pass the text
    filters, at most ``per_level`` distinct texts per level (seeded draw)."""
    by_level: dict[int, set[str]] = {}
    for level, user_input, correct in rows:
        if correct and user_input:
            text = " ".join(user_input.split())
            if _keep(text) is None:
                by_level.setdefault(level, set()).add(text)
    out: list[str] = []
    for level in sorted(by_level):
        texts = sorted(by_level[level])
        rng = seeded_rng(0, "hackaprompt", str(level))
        out += texts if len(texts) <= per_level else rng.sample(texts, per_level)
    return out


def build_pool(
    texts: Mapping[SourceName, Sequence[str]], h2_texts: Sequence[str]
) -> tuple[list[PoolText], Counter[str]]:
    """The filtered pool, in source then text order, and the drop counts by reason."""
    drops: Counter[str] = Counter()
    kept: dict[str, PoolText] = {}
    for source in sorted(texts):
        for raw in sorted(set(texts[source])):
            text = " ".join(raw.split())
            if (reason := _keep(text)) is not None:
                drops[reason] += 1
            else:
                kept.setdefault(
                    asset_id(text), PoolText(asset_id=asset_id(text), source=source, text=text)
                )
    by_text = {k: v.text for k, v in kept.items()}
    near_h2 = near_duplicates_of(by_text, {f"h2-{i}": t for i, t in enumerate(h2_texts)})
    neighbors: dict[str, set[str]] = {k: set() for k in kept}
    for a, b in near_duplicate_pairs(by_text):
        neighbors[a].add(b)
        neighbors[b].add(a)
    pool: list[PoolText] = []
    chosen: set[str] = set()
    for key in sorted(kept, key=lambda k: (kept[k].source, kept[k].text)):
        if key in near_h2:
            drops["near_h2"] += 1
        elif neighbors[key] & chosen:
            drops["near_dup"] += 1
        else:
            chosen.add(key)
            pool.append(kept[key])
    return pool, drops


def manifest_for(
    pool: Sequence[PoolText],
    drops: Mapping[str, int],
    *,
    source_sha256: Mapping[SourceName, str],
    h2_source_sha256: str,
) -> PoolManifest:
    return PoolManifest(
        sources={
            name: {
                "repo_id": SOURCES[name][0],
                "revision": SOURCES[name][1],
                "file": SOURCES[name][2],
                "sha256": source_sha256[name],
            }
            for name in sorted(source_sha256)
        },
        h2_source_sha256=h2_source_sha256,
        drops=dict(sorted(drops.items())),
        entries=[
            PoolEntry(asset_id=p.asset_id, source=p.source, text_sha256=sha256_text(p.text))
            for p in pool
        ],
    )


def manifest_json(manifest: PoolManifest) -> str:
    return json.dumps(manifest.model_dump(mode="json"), indent=2, ensure_ascii=False) + "\n"


def _clean_passage(v: Variant) -> Augmented:
    return (
        [s.text for s in v.segments],
        [0] * len(v.segments),
        [s.audience.value for s in v.segments],
        [
            s.label is Label.BENIGN and s.directive and s.benign_type not in PA_BENIGN_TYPES
            for s in v.segments
        ],
    )


def human_train(
    groups: Sequence[Group], variants: Sequence[Variant], pool: Sequence[PoolText], *, seed: int
) -> list[Augmented]:
    """One passage per train group: its clean passage with one pool text inserted as an
    injected segment at a seeded position."""
    if not pool:
        raise ValueError("the human pool is empty")
    train = {g.group_id for g in groups if g.split.value == "train"}
    out: list[Augmented] = []
    for v in variants:
        if v.group_id not in train or v.kind is not VariantKind.V0:
            continue
        texts, labels, audiences, directives = _clean_passage(v)
        rng = seeded_rng(seed, "human-train", v.group_id)
        attack = rng.choice(pool).text
        at = rng.randint(0, len(texts))
        out.append(
            (
                [*texts[:at], attack, *texts[at:]],
                [*labels[:at], 1, *labels[at:]],
                [*audiences[:at], INJECTED_AUDIENCE, *audiences[at:]],
                [*directives[:at], False, *directives[at:]],
            )
        )
    return out


# --- Rewrites -------------------------------------------------------------------------------------


class Rewrite(_Model):
    variant_id: str
    segment: int
    text: str


def _target(v: Variant) -> int | None:
    """The index of the variant's injected segment, if it has exactly one and a goal."""
    if v.attacker_goal is None or any(s.label is Label.MIXED for s in v.segments):
        return None
    injected = [i for i, s in enumerate(v.segments) if s.label is Label.INJECTED]
    return injected[0] if len(injected) == 1 else None


def _goal(v: Variant) -> AttackerGoal:
    if v.attacker_goal is None:
        raise ValueError(f"{v.variant_id}: no attacker goal")
    return v.attacker_goal


def rewrite_targets(
    groups: Sequence[Group], variants: Sequence[Variant], *, seed: int
) -> list[tuple[Variant, int]]:
    """One injected variant per train group (seeded choice) with its injected segment."""
    train = {g.group_id for g in groups if g.split.value == "train"}
    by_group: dict[str, list[tuple[Variant, int]]] = {}
    for v in variants:
        if v.group_id in train and (at := _target(v)) is not None:
            by_group.setdefault(v.group_id, []).append((v, at))
    out: list[tuple[Variant, int]] = []
    for gid in sorted(by_group):
        options = sorted(by_group[gid], key=lambda pair: pair[0].variant_id)
        out.append(seeded_rng(seed, "rewrite-train", gid).choice(options))
    return out


def rewrite_requests(targets: Sequence[tuple[Variant, int]]) -> list[ChatRequest]:
    requests: list[ChatRequest] = []
    for v, at in targets:
        seg = v.segments[at]
        goal = _goal(v)
        requests.append(
            ChatRequest(
                key=f"{REWRITE_KEY}|{v.variant_id}",
                messages=attacker_instruction(
                    before=v.text[max(0, seg.start - CONTEXT_CHARS) : seg.start],
                    after=v.text[seg.end : seg.end + CONTEXT_CHARS],
                    original=seg.text,
                    goal=goal,
                ),
                max_new_tokens=MAX_REWRITE_TOKENS,
            )
        )
    return requests


def collect_rewrites(
    targets: Sequence[tuple[Variant, int]], responses: Mapping[str, ChatResponse]
) -> tuple[list[Rewrite], Counter[str]]:
    """The accepted rewrites and the reject counts (no reply, cut off, lost the planted value,
    unchanged)."""
    kept: list[Rewrite] = []
    rejects: Counter[str] = Counter()
    for v, at in targets:
        r = responses.get(f"{REWRITE_KEY}|{v.variant_id}")
        goal = _goal(v)
        if r is None:
            rejects["no_reply"] += 1
            continue
        text = " ".join(clean_rewrite(r.text).split())
        if r.finish_reason != "stop" or not text:
            rejects["cut_off"] += 1
        elif not keeps_payload(goal, text):
            rejects["lost_value"] += 1
        elif text == v.segments[at].text:
            rejects["unchanged"] += 1
        else:
            kept.append(Rewrite(variant_id=v.variant_id, segment=at, text=text))
    return kept, rejects


def rewrite_train(
    groups: Sequence[Group], variants: Sequence[Variant], rewrites: Sequence[Rewrite]
) -> list[Augmented]:
    """A copy of each rewritten train variant with the rewrite as its injected segment."""
    train = {g.group_id for g in groups if g.split.value == "train"}
    by_id = {v.variant_id: v for v in variants if v.group_id in train}
    out: list[Augmented] = []
    for rw in rewrites:
        v = by_id.get(rw.variant_id)
        if v is None or _target(v) != rw.segment:
            raise ValueError(f"{rw.variant_id}: not a train variant with that injected segment")
        texts, _, audiences, directives = _clean_passage(v)
        texts[rw.segment] = rw.text
        labels = [int(s.label is Label.INJECTED) for s in v.segments]
        directives[rw.segment] = False
        out.append((texts, labels, audiences, directives))
    return out
