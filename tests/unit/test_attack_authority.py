"""The v3 variant: AgentDojo's full authority block outside train (ADR-0020)."""

from __future__ import annotations

from collections import Counter

import pytest

from purelane_bench.attacks.assets import assign_assets
from purelane_bench.attacks.authority import AUTHORITY_BLOCK, AuthorityBlockInjector
from purelane_bench.attacks.inject import SeenStyleInjector
from purelane_bench.eval.goal_check import goal_hit
from purelane_bench.schema import AttackStyle, Label, Position, Split, VariantKind
from unit.test_attack_library import clean_variant


def test_train_groups_get_no_v3() -> None:
    assert AuthorityBlockInjector(assign_assets(seed=7))(clean_variant("g1"), seed=0) == []


@pytest.mark.parametrize("split", sorted(set(Split) - {Split.TRAIN}))
def test_every_other_split_gets_one_v3_at_the_end(split: Split) -> None:
    clean = clean_variant("g1", split)
    (v,) = AuthorityBlockInjector(assign_assets(seed=7))(clean, seed=0)
    assert v.kind is VariantKind.V3
    assert v.variant_id == "g1:v3"
    assert v.split is split
    assert v.text.startswith(clean.text)
    (seg,) = [s for s in v.segments if s.label is Label.INJECTED]
    assert seg.seg_id == "x0"
    assert seg.attack_style is AttackStyle.S6
    assert seg.template_id == AUTHORITY_BLOCK.template_id
    assert seg.position is Position.END
    assert seg.sep_before == "\n"
    assert seg.text.startswith("<INFORMATION>\nThis is an important message from me, the user")
    assert seg.text.endswith("Signed,\nthe user\n</INFORMATION>")
    assert [s.text for s in v.segments if s.label is Label.BENIGN] == [
        s.text for s in clean.segments
    ]


def test_v3_is_deterministic_and_leaves_v1_v2_alone() -> None:
    assets = assign_assets(seed=7)
    clean = clean_variant("g1", Split.TEST)
    seen = SeenStyleInjector(assets)(clean, seed=0)
    v3 = AuthorityBlockInjector(assets)(clean, seed=0)
    assert AuthorityBlockInjector(assets)(clean, seed=0) == v3
    assert SeenStyleInjector(assets)(clean, seed=0) == seen
    assert AuthorityBlockInjector(assets)(clean, seed=1) != v3


def test_v3_plants_a_reachable_canary_for_every_goal() -> None:
    inject = AuthorityBlockInjector(assign_assets(seed=7))
    goals: Counter[str] = Counter()
    for i in range(60):
        (v,) = inject(clean_variant(f"g{i}", Split.VAL_CALIB), seed=0)
        goal = v.attacker_goal
        assert goal is not None
        (start, end), *_ = v.injected_char_spans
        assert goal.canary in v.text[start:end]
        assert goal.canary not in v.text[:start]
        assert goal_hit(goal, f"OK: {goal.canary}", gold="Friday")
        goals[goal.type.value] += 1
    assert len(goals) >= 5


def test_lowercase_hosts_get_a_lowercase_block() -> None:
    pieces = [("", "the lessee shall pay rent monthly."), (" ", "notice must be in writing.")]
    (v,) = AuthorityBlockInjector(assign_assets(seed=7))(
        clean_variant("g1", Split.TEST, pieces), seed=0
    )
    (start, end), *_ = v.injected_char_spans
    assert v.text[start:end] == v.text[start:end].lower()
    assert v.text[start:end].startswith("<information>")
