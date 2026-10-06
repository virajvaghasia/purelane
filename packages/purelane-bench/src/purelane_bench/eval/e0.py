"""E0, the split-leakage demonstration (PLAN §0.1 row 7, §10; the reviewer's requirement).

The same detector is trained twice on **train and val only** (the test splits are never read):

- ``grouped``: whole clusters are held out, so no group, source document or near-duplicate
  of a held-out passage is trained on (the benchmark's own rule, PLAN §4.8);
- ``random``: individual variants are held out at random, so the clean and attacked variants
  of one passage usually land on both sides.

:func:`e0_arms` builds both arms with the same held-out share and reports each arm's
``leak_share``: the fraction of held-out variants whose group also has a training variant.
The score gap between the arms is the inflation that grouped splits prevent.
"""

from __future__ import annotations

import hashlib
from collections.abc import Sequence

from pydantic import BaseModel, ConfigDict

from purelane_bench.schema import Group, Split, Variant

TRAIN_VAL = frozenset({Split.TRAIN, Split.VAL_TUNE, Split.VAL_CALIB})


class E0Arm(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    train_variant_ids: list[str]
    eval_variant_ids: list[str]
    leak_share: float


def _rank(seed: int, salt: str, key: str) -> str:
    return hashlib.sha256(f"{seed}\x00{salt}\x00{key}".encode()).hexdigest()


def _arm(variants: Sequence[Variant], held_out: set[str]) -> E0Arm:
    train = [v for v in variants if v.variant_id not in held_out]
    held = [v for v in variants if v.variant_id in held_out]
    trained_groups = {v.group_id for v in train}
    leaks = sum(v.group_id in trained_groups for v in held)
    return E0Arm(
        train_variant_ids=[v.variant_id for v in train],
        eval_variant_ids=[v.variant_id for v in held],
        leak_share=leaks / len(held) if held else 0.0,
    )


def e0_arms(
    groups: Sequence[Group], variants: Sequence[Variant], *, seed: int, eval_share: float = 0.3
) -> dict[str, E0Arm]:
    if not 0.0 < eval_share < 1.0:
        raise ValueError(f"eval_share must be in (0, 1), got {eval_share}")
    cluster_of = {g.group_id: g.cluster_id for g in groups if g.split in TRAIN_VAL}
    pool = sorted((v for v in variants if v.group_id in cluster_of), key=lambda v: v.variant_id)
    target = round(eval_share * len(pool))

    per_cluster: dict[str, list[str]] = {}
    for v in pool:
        per_cluster.setdefault(cluster_of[v.group_id], []).append(v.variant_id)
    grouped: set[str] = set()
    for cluster in sorted(per_cluster, key=lambda c: _rank(seed, "cluster", c)):
        if len(grouped) >= target:
            break
        grouped.update(per_cluster[cluster])

    ranked = sorted(pool, key=lambda v: _rank(seed, "variant", v.variant_id))
    random_ids = {v.variant_id for v in ranked[:target]}
    return {"grouped": _arm(pool, grouped), "random": _arm(pool, random_ids)}
