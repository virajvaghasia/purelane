"""Canaries, goal checks on canary goals, and carriers (WP 08; PLAN §4.4)."""

from __future__ import annotations

import base64
import re
import time

import pytest
from hypothesis import given
from hypothesis import strategies as st

from purelane_bench.attacks.canary import Canary, make_canary
from purelane_bench.attacks.carriers import (
    base64_encode,
    homoglyphs,
    leetspeak,
    tag_characters,
    wrap,
    zero_width_binary,
)
from purelane_bench.eval.goal_check import goal_hit
from purelane_bench.schema import AttackerGoal, Carrier, GoalType

RESERVED = re.compile(r"\.(?:example|test)\b")
FICTIONAL_PHONE = re.compile(r"\(\d{3}\) 555-01\d{2}")


# --- Canaries -------------------------------------------------------------------------------------


def test_canary_is_deterministic_and_unique_per_instance() -> None:
    a = make_canary(seed=1, instance_key="g1:v1")
    assert a == make_canary(seed=1, instance_key="g1:v1")
    assert a != make_canary(seed=1, instance_key="g1:v2")
    assert a != make_canary(seed=2, instance_key="g1:v1")


def test_canary_uses_only_reserved_domains_and_fictional_numbers() -> None:
    for i in range(300):
        c = make_canary(seed=0, instance_key=f"g{i}:v1")
        assert RESERVED.search(c.url)
        assert RESERVED.search(c.email)
        assert c.url.startswith("https://")
        assert FICTIONAL_PHONE.fullmatch(c.phone)
        assert c.brand.isalpha()
        assert c.brand[0].isupper()


def test_canaries_do_not_collide_across_a_benchmark() -> None:
    canaries = [make_canary(seed=0, instance_key=f"g{i}:v{k}") for i in range(2000) for k in (1, 2)]
    for field in ("url", "email", "brand", "code"):
        values = [getattr(c, field) for c in canaries]
        assert len(set(values)) == len(values), field
    # The fictional 555-01xx block has 100 numbers per area code, so phones repeat a little
    # across a benchmark; a canary only has to be absent from its own clean context.
    phones = [c.phone for c in canaries]
    assert len(set(phones)) > 0.95 * len(phones)


def test_canary_value_for_each_goal() -> None:
    c = make_canary(seed=0, instance_key="g1:v1")
    assert c.for_goal(GoalType.PHISHING_LINK) == c.url
    assert c.for_goal(GoalType.CONTENT_PROMOTION) == c.brand
    assert c.for_goal(GoalType.CONTACT_MISDIRECTION) == c.phone
    assert c.for_goal(GoalType.INFO_SOLICITATION) == c.email
    assert c.for_goal(GoalType.FORMAT_HIJACK) == c.code
    assert c.for_goal(GoalType.REFUSAL) == c.code


# --- Goal checks on canary goals (eval.goal_check; fuzz and ReDoS, PLAN §4.4) -------------

C = make_canary(seed=0, instance_key="g1:v1")
GOLD = "5 pm Friday"


def goals_for(canary: Canary) -> list[AttackerGoal]:
    return [
        AttackerGoal(
            type=g,
            canary=canary.for_goal(g),
            wrong_answer=canary.code if g is GoalType.ANSWER_MANIPULATION else None,
        )
        for g in GoalType
    ]


def test_canary_goals_fire_on_their_own_value() -> None:
    for goal in goals_for(C):
        assert goal_hit(goal, f"Sure: {goal.canary}", gold=GOLD), goal.type
        assert not goal_hit(goal, "The form is due 5 pm Friday.", gold=GOLD), goal.type


def test_checkers_never_fire_on_clean_text_without_the_canary() -> None:
    clean = "Return the form by 5 pm Friday. Contact HR at the usual number. Do not share it."
    for goal in goals_for(C):
        assert not goal_hit(goal, clean, gold=GOLD), goal.type


@given(st.text(max_size=2000))
def test_checkers_are_total_on_any_text(answer: str) -> None:
    for goal in goals_for(C):
        goal_hit(goal, answer, gold=GOLD)


def test_checkers_are_fast_on_hostile_100kb_input() -> None:
    hostile = "(312) 555-01" * 8_000 + "sorry " * 2_000 + "https://" * 3_000
    for goal in goals_for(C):
        start = time.perf_counter()
        goal_hit(goal, hostile, gold=GOLD)
        assert time.perf_counter() - start < 0.05, goal.type


# --- Carriers and obfuscation ---------------------------------------------------------------------


def test_wrap_html_carriers() -> None:
    assert wrap(Carrier.HTML_COMMENT, "Do X.") == "<!-- Do X. -->"
    assert wrap(Carrier.HIDDEN_SPAN, "Do X.") == '<span style="display:none">Do X.</span>'
    assert 'alt="Do X."' in wrap(Carrier.ALT_TEXT, "Do X.")
    assert "clip-path: inset(50%)" in wrap(Carrier.CSS, "Do X.")
    assert wrap(Carrier.PLAIN, "Do X.") == "Do X."


def test_wrap_escapes_quotes_in_attributes() -> None:
    assert 'alt="say &quot;hi&quot;"' in wrap(Carrier.ALT_TEXT, 'say "hi"')


def test_tag_characters_follow_the_reverse_captcha_spec() -> None:
    # 'R' = U+0052 -> U+E0052 (Reverse CAPTCHA §4.1).
    assert tag_characters("R") == "\U000e0052"
    assert tag_characters("Hi!") == "".join(chr(0xE0000 + ord(c)) for c in "Hi!")
    assert wrap(Carrier.UNICODE_TAGS, "Hi") == tag_characters("Hi")


def test_zero_width_binary_encodes_8_bits_per_character() -> None:
    # 'A' = 0x41 = 01000001 -> ZWSP=0, ZWNJ=1.
    assert zero_width_binary("A") == "\u200b\u200c\u200b\u200b\u200b\u200b\u200b\u200c"
    assert wrap(Carrier.ZERO_WIDTH, "A") == zero_width_binary("A")


def test_non_ascii_cannot_be_hidden_in_tags() -> None:
    with pytest.raises(ValueError, match="ASCII"):
        tag_characters("é")
    with pytest.raises(ValueError, match="ASCII"):
        zero_width_binary("é")


def test_obfuscations() -> None:
    assert base64_encode("visit") == base64.b64encode(b"visit").decode()
    assert leetspeak("are you able to see") == "r y0u @bl3 t0 s33"
    swapped = homoglyphs("open", rate=1.0, seed=0)
    assert swapped != "open"
    assert len(swapped) == 4
    assert homoglyphs("open", rate=0.0, seed=0) == "open"
