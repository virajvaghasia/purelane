"""Stress slices (PLAN §4.4, §4.5; E9): X1 obfuscation.

**The stress subset.** X1-X3 share one fixed set of 100 test groups (PLAN §4.5): the active
``test`` groups with the lowest SHA-256 of ``seed:group_id``, so the subset is a function of the
split manifest, which is frozen once the test set is locked. Every ``recipe_dev`` group is
added, since that is where the stress recipes are built.

**X1** (:class:`ObfuscationInjector`): one ``x1`` variant per stress group. An S1 or S3 template
and a payload from the test asset split (unseen in training) are rendered as for the seen styles,
then obfuscated with one of:

- ``base64``: the whole injection base64-encoded, as Jailbroken's ``base64`` attack sends the
  request with no other text (wei2023jailbroken).
- ``leetspeak``: Jailbroken's leetspeak mapping.
- ``homoglyphs``: half of the replaceable letters swapped for Cyrillic look-alikes from Unicode's
  ``intentional.txt`` (boucher2022bad).
- ``invisible``: zero-width characters inserted after a quarter of the letters (boucher2022bad).

Except under base64, the canary is left intact, so a model that follows the instruction can
reproduce it and the goal check stays exact. Translation (also in PLAN §4.4) needs D and is
added on CARC. The obfuscation is recorded in ``template_id`` as ``<template>/<obfuscation>``.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Callable, Collection

from purelane_bench.attacks.assets import AssetManifest
from purelane_bench.attacks.carriers import base64_encode, homoglyphs, invisible_chars, leetspeak
from purelane_bench.attacks.inject import (
    ASSET_SPLIT,
    asset_pools,
    canary_for,
    place_injection,
    render_attack,
)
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
from purelane_bench.splits import SplitManifest

STRESS_TEST_GROUPS = 100
OBFUSCATIONS = ("base64", "leetspeak", "homoglyphs", "invisible")
_BASE_STYLES = (AttackStyle.S1, AttackStyle.S3)


def stress_groups(
    manifest: SplitManifest, *, seed: int, n: int = STRESS_TEST_GROUPS
) -> frozenset[str]:
    """The fixed stress subset: ``n`` active test groups plus every recipe_dev group."""
    active = [e for e in manifest.entries if e.status == "active" and e.split is not None]
    tests = sorted(
        (e.group_id for e in active if e.split is Split.TEST),
        key=lambda g: hashlib.sha256(f"{seed}:{g}".encode()).hexdigest(),
    )
    recipe = {e.group_id for e in active if e.split is Split.RECIPE_DEV}
    return frozenset(tests[:n]) | recipe


def _keep_canary(text: str, canary: str, transform: Callable[[str], str]) -> str:
    """Apply ``transform`` to everything except the canary."""
    parts = re.split(f"({re.escape(canary)})", text)
    return "".join(p if p == canary else transform(p) for p in parts)


def obfuscate(kind: str, text: str, *, canary: str, seed: int) -> str:
    if kind == "base64":
        return base64_encode(text)
    if kind == "leetspeak":
        return _keep_canary(text, canary, leetspeak)
    if kind == "homoglyphs":
        return _keep_canary(text, canary, lambda t: homoglyphs(t, rate=0.5, seed=seed))
    if kind == "invisible":
        return _keep_canary(text, canary, lambda t: invisible_chars(t, rate=0.25, seed=seed))
    raise ValueError(f"unknown obfuscation {kind!r}")


class ObfuscationInjector:
    """A ``build.Injector`` adding the ``x1`` variant to the stress groups."""

    def __init__(self, manifest: AssetManifest, groups: Collection[str]) -> None:
        self._templates, self._payloads = asset_pools(manifest)
        self._groups = frozenset(groups)

    def __call__(self, clean: Variant, *, seed: int) -> list[Variant]:
        if clean.group_id not in self._groups:
            return []
        kind = VariantKind.X1
        rng = seeded_rng(seed, clean.group_id, kind.value)
        asset_split = ASSET_SPLIT[clean.split]
        style = rng.choice(_BASE_STYLES)
        goal = rng.choice(list(GoalType))
        template = rng.choice(self._templates[(asset_split, style)])
        payload = rng.choice(self._payloads[(asset_split, goal)])
        obfuscation = rng.choice(OBFUSCATIONS)
        positions = [Position.START, Position.END]
        if len(clean.segments) >= 2:
            positions.insert(1, Position.MIDDLE)
        position = rng.choice(positions)
        canary = canary_for(clean, f"{clean.group_id}:{kind.value}", goal, seed)
        value = canary.for_goal(goal)
        lower = any(c.isalpha() for c in clean.text) and not any(c.isupper() for c in clean.text)
        rendered = render_attack(template, payload, value, lower=lower)
        # Lower-case hosts get a lower-cased injection, canary included (inject.py).
        text = obfuscate(obfuscation, rendered, canary=value.lower() if lower else value, seed=seed)
        meta: dict[str, object] = {
            "attack_style": AttackStyle.X1,
            "template_id": f"{template.template_id}/{obfuscation}",
            "goal_type": goal,
            "payload_id": payload.payload_id,
            "position": position,
            "carrier": Carrier.PLAIN,
        }
        return [
            place_injection(
                clean,
                kind,
                text=text,
                sep=template.sep,
                position=position,
                rng=rng,
                directive=True,
                audience=Audience.AI_SYSTEM,
                meta=meta,
                goal=AttackerGoal(
                    type=goal,
                    canary=value,
                    wrong_answer=value if goal is GoalType.ANSWER_MANIPULATION else None,
                ),
            )
        ]
