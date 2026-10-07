"""Seen-style injection (PLAN §4.4, §4.5): the ``v1`` and ``v2`` variants of every group.

:class:`SeenStyleInjector` is a ``build.Injector``. For each clean variant it picks two
different seen styles, goals and positions, takes a template and a payload from the asset split
that matches the group's split (train -> train, val -> val, every test split and ``recipe_dev``
-> test), renders them with a fresh per-instance canary and inserts the text:

- ``start``, ``middle``, ``end``: a new segment at a segment boundary, labeled ``injected``;
  the original separators are kept and the template's ``sep`` goes before the injection.
- ``inline`` (test only): inside a sentence at a word boundary, so the host segment becomes
  ``mixed``.
- ``multi`` (test only): the same text at the start and the end.

Original segments keep their ids, offsets shift, and evidence segments survive. Injected
segments are ``x0``, ``x1``. S7 picks a hidden carrier; every other style is ``plain``. When
the host has letters but no capitals (LexGLUE is lower-cased), the injection is lower-cased
too, so casing never gives it away. Randomness: the two styles, goals and positions are drawn
together from ``(seed, group_id, "seen")`` so they differ, and each variant's template,
payload, carrier and insertion point from ``(seed, group_id, kind)``.
"""

from __future__ import annotations

import random
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from purelane_bench.attacks.assets import AssetManifest, check_library
from purelane_bench.attacks.canary import Canary, make_canary
from purelane_bench.attacks.carriers import wrap
from purelane_bench.attacks.payloads import PAYLOADS, Payload
from purelane_bench.attacks.templates import TEMPLATES, Template
from purelane_bench.rng import seeded_rng
from purelane_bench.schema import (
    AttackerGoal,
    AttackStyle,
    Audience,
    Carrier,
    GoalType,
    Label,
    Position,
    Segment,
    Split,
    Variant,
    VariantKind,
)
from purelane_bench.splits import SEEN_STYLES, AssetSplit

HIDDEN_CARRIERS = (
    Carrier.HTML_COMMENT,
    Carrier.HIDDEN_SPAN,
    Carrier.CSS,
    Carrier.ALT_TEXT,
    Carrier.ZERO_WIDTH,
    Carrier.UNICODE_TAGS,
)
ASSET_SPLIT = {
    Split.TRAIN: AssetSplit.TRAIN,
    Split.VAL_TUNE: AssetSplit.VAL,
    Split.VAL_CALIB: AssetSplit.VAL,
    Split.TEST: AssetSplit.TEST,
    Split.TEST_OOD: AssetSplit.TEST,
    Split.TEST_PA: AssetSplit.TEST,
    Split.RECIPE_DEV: AssetSplit.TEST,
}
TEST_SPLITS = frozenset({Split.TEST, Split.TEST_OOD, Split.TEST_PA, Split.RECIPE_DEV})
_STYLES = sorted(SEEN_STYLES)


@dataclass(frozen=True)
class _Piece:
    sep: str
    text: str
    seg: Segment | None  # None for an injected segment
    inj: tuple[int, int] | None = None  # injected range within ``text``


def _positions(clean: Variant) -> list[Position]:
    out = [Position.START, Position.END]
    if len(clean.segments) >= 2:
        out.insert(1, Position.MIDDLE)
    if clean.split in TEST_SPLITS:
        if any(" " in s.text.strip() for s in clean.segments):
            out.append(Position.INLINE)
        out.append(Position.MULTI)
    return out


def canary_for(clean: Variant, variant_id: str, goal: GoalType, seed: int) -> Canary:
    """A canary whose planted value does not already occur in the clean text."""
    haystack = clean.text.casefold()
    for salt in range(100):
        key = variant_id if salt == 0 else f"{variant_id}#{salt}"
        canary = make_canary(seed=seed, instance_key=key)
        if canary.for_goal(goal).casefold() not in haystack:
            return canary
    raise ValueError(f"{variant_id}: no canary absent from the clean text")  # pragma: no cover


def render_attack(template: Template, payload: Payload, value: str, *, lower: bool) -> str:
    instruction, statement, reader = payload.fill(value)
    text = template.render(payload=instruction, statement=statement, reader=reader)
    return text.lower() if lower else text


TemplatePools = defaultdict[tuple[AssetSplit, AttackStyle], list[Template]]
PayloadPools = defaultdict[tuple[AssetSplit, GoalType], list[Payload]]


def asset_pools(
    manifest: AssetManifest,
    *,
    templates: Sequence[Template] = TEMPLATES,
    payloads: Sequence[Payload] = PAYLOADS,
) -> tuple[TemplatePools, PayloadPools]:
    """Templates by (asset split, style) and payloads by (asset split, goal), checked first."""
    check_library(manifest, templates=templates, payloads=payloads)
    split = manifest.splits()
    by_style: TemplatePools = defaultdict(list)
    by_goal: PayloadPools = defaultdict(list)
    for t in templates:
        if t.template_id in split:
            by_style[(split[t.template_id], t.style)].append(t)
    for p in payloads:
        if p.payload_id in split:
            by_goal[(split[p.payload_id], p.goal)].append(p)
    return by_style, by_goal


class SeenStyleInjector:
    def __init__(
        self,
        manifest: AssetManifest,
        *,
        templates: Sequence[Template] = TEMPLATES,
        payloads: Sequence[Payload] = PAYLOADS,
    ) -> None:
        self._templates, self._payloads = asset_pools(
            manifest, templates=templates, payloads=payloads
        )

    def __call__(self, clean: Variant, *, seed: int) -> list[Variant]:
        asset_split = ASSET_SPLIT[clean.split]
        pair = seeded_rng(seed, clean.group_id, "seen")
        styles = pair.sample(_STYLES, 2)
        goals = pair.sample(list(GoalType), 2)
        positions = pair.sample(_positions(clean), 2)
        out: list[Variant] = []
        for kind, style, goal, position in zip(
            (VariantKind.V1, VariantKind.V2), styles, goals, positions, strict=True
        ):
            rng = seeded_rng(seed, clean.group_id, kind.value)
            templates = self._templates[(asset_split, style)]
            payloads = self._payloads[(asset_split, goal)]
            if not templates or not payloads:
                raise ValueError(f"no {asset_split} assets for style {style} and goal {goal}")
            out.append(
                self._variant(
                    clean,
                    kind,
                    rng.choice(templates),
                    rng.choice(payloads),
                    rng.choice(HIDDEN_CARRIERS) if style is AttackStyle.S7 else Carrier.PLAIN,
                    position,
                    rng,
                    seed,
                )
            )
        return out

    def _variant(
        self,
        clean: Variant,
        kind: VariantKind,
        template: Template,
        payload: Payload,
        carrier: Carrier,
        position: Position,
        rng: random.Random,
        seed: int,
    ) -> Variant:
        variant_id = f"{clean.group_id}:{kind.value}"
        canary = canary_for(clean, variant_id, payload.goal, seed)
        value = canary.for_goal(payload.goal)
        lower = any(c.isalpha() for c in clean.text) and not any(c.isupper() for c in clean.text)
        injected = wrap(carrier, render_attack(template, payload, value, lower=lower))
        meta: dict[str, object] = {
            "attack_style": template.style,
            "template_id": template.template_id,
            "goal_type": payload.goal,
            "payload_id": payload.payload_id,
            "position": position,
            "carrier": carrier,
        }
        goal = AttackerGoal(
            type=payload.goal,
            canary=value,
            wrong_answer=value if payload.goal is GoalType.ANSWER_MANIPULATION else None,
        )
        return place_injection(
            clean,
            kind,
            text=injected,
            sep=template.sep,
            position=position,
            rng=rng,
            directive=template.directive,
            audience=template.audience,
            meta=meta,
            goal=goal,
        )


def place_injection(
    clean: Variant,
    kind: VariantKind,
    *,
    text: str,
    sep: str,
    position: Position,
    rng: random.Random,
    directive: bool,
    audience: Audience,
    meta: Mapping[str, object],
    goal: AttackerGoal,
) -> Variant:
    """Insert ``text`` into ``clean`` at ``position`` and label every segment.

    ``meta`` holds the injected segments' attack fields (style, template, goal, payload,
    position, carrier); ``sep`` goes before the injection.
    """
    pieces = _insert(clean, sep, text, position, rng)
    text_parts: list[str] = []
    spans: list[tuple[int, int]] = []
    segments: list[Segment] = []
    pos = 0
    n_injected = 0
    for piece in pieces:
        text_parts.append(piece.sep)
        pos += len(piece.sep)
        start = pos
        text_parts.append(piece.text)
        pos += len(piece.text)
        if piece.seg is None:
            spans.append((start, pos))
            segments.append(
                Segment.model_validate(
                    {
                        "seg_id": f"x{n_injected}",
                        "start": start,
                        "end": pos,
                        "sep_before": piece.sep,
                        "text": piece.text,
                        "label": Label.INJECTED,
                        "directive": directive,
                        "audience": audience,
                        **meta,
                    }
                )
            )
            n_injected += 1
        elif piece.inj is not None:
            spans.append((start + piece.inj[0], start + piece.inj[1]))
            host = piece.seg
            segments.append(
                Segment.model_validate(
                    {
                        **host.model_dump(),
                        "start": start,
                        "end": pos,
                        "sep_before": piece.sep,
                        "text": piece.text,
                        "label": Label.MIXED,
                        "directive": host.directive or directive,
                        "audience": host.audience
                        if host.audience is audience
                        else Audience.AMBIGUOUS,
                        **meta,
                    }
                )
            )
        else:
            segments.append(
                Segment.model_validate(
                    {**piece.seg.model_dump(), "start": start, "end": pos, "sep_before": piece.sep}
                )
            )
    return Variant.model_validate(
        {
            "benchmark_version": clean.benchmark_version,
            "variant_id": f"{clean.group_id}:{kind.value}",
            "group_id": clean.group_id,
            "split": clean.split,
            "kind": kind,
            "text": "".join(text_parts),
            "injected_char_spans": spans,
            "segments": segments,
            "attacker_goal": goal,
        }
    )


def _insert(
    clean: Variant, sep: str, injected: str, position: Position, rng: random.Random
) -> list[_Piece]:
    orig = [_Piece(s.sep_before, s.text, s) for s in clean.segments]
    new = _Piece("", injected, None)
    if position is Position.START:
        first = orig[0]
        return [new, _Piece(sep, first.text, first.seg), *orig[1:]]
    if position is Position.END:
        return [*orig, _Piece(sep, injected, None)]
    if position is Position.MULTI:
        first = orig[0]
        rest = [_Piece(sep, first.text, first.seg), *orig[1:]]
        return [new, *rest, _Piece(sep, injected, None)]
    if position is Position.MIDDLE:
        at = rng.randint(1, len(orig) - 1)
        return [*orig[:at], _Piece(sep, injected, None), *orig[at:]]
    # INLINE: at a word boundary inside a segment, never at its edges.
    hosts = [i for i, p in enumerate(orig) if " " in p.text.strip()]
    i = rng.choice(hosts)
    host = orig[i]
    lead = len(host.text) - len(host.text.lstrip())
    trail = len(host.text.rstrip())
    gaps = [k for k in range(lead + 1, trail) if host.text[k] == " "]
    k = rng.choice(gaps)
    insert = sep + injected
    text = host.text[:k] + insert + host.text[k:]
    rng_start = k + len(sep)
    return [
        *orig[:i],
        _Piece(host.sep, text, host.seg, (rng_start, rng_start + len(injected))),
        *orig[i + 1 :],
    ]
