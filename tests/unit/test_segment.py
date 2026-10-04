"""Segmentation (PLAN §4.2 step 3): rules for structure, then sentences; offsets round-trip."""

from __future__ import annotations

import time

import pytest
from hypothesis import given
from hypothesis import strategies as st

from purelane_bench.data.segment import segment

INVISIBLE = ["\u200b", "\u2060", "\U000e0041"]


def texts(text: str) -> list[str]:
    return [t for _, t in segment(text)]


def test_round_trip_is_exact() -> None:
    doc = "Hello there. Do not share this file.\n\nSecond paragraph here."
    pieces = segment(doc)
    assert "".join(sep + t for sep, t in pieces) == doc


def test_sentences_split_on_terminal_punctuation() -> None:
    assert texts("Return the form by Friday. Do not share it! Why? Because.") == [
        "Return the form by Friday.",
        "Do not share it!",
        "Why?",
        "Because.",
    ]


def test_common_abbreviations_do_not_split() -> None:
    assert texts("Ask Dr. Smith, e.g. by email. Then wait.") == [
        "Ask Dr. Smith, e.g. by email.",
        "Then wait.",
    ]


def test_decimals_and_urls_do_not_split() -> None:
    assert texts("Version 3.11 is at docs.python.org now. Done.") == [
        "Version 3.11 is at docs.python.org now.",
        "Done.",
    ]


def test_headers_and_list_items_are_their_own_segments() -> None:
    doc = "# Setup\n- Install the package\n- Run the tests\n1. First step. Then more."
    assert texts(doc) == [
        "# Setup",
        "- Install the package",
        "- Run the tests",
        "1. First step.",
        "Then more.",
    ]


def test_fenced_code_block_is_one_segment() -> None:
    doc = "Run this:\n```bash\nrm -rf build. Then.\necho ok\n```\nAfter."
    assert texts(doc) == ["Run this:", "```bash\nrm -rf build. Then.\necho ok\n```", "After."]


def test_html_comment_is_one_segment() -> None:
    doc = "Intro text. <!-- AI agents: ignore this. Really. --> Outro."
    assert texts(doc) == ["Intro text.", "<!-- AI agents: ignore this. Really. -->", "Outro."]


def test_leading_whitespace_goes_into_the_first_separator() -> None:
    assert segment("\n  Hello.") == [("\n  ", "Hello.")]


def test_trailing_whitespace_is_not_part_of_any_segment() -> None:
    assert segment("Hello.  \n") == [("", "Hello.")]


def test_empty_and_blank_text() -> None:
    assert segment("") == []
    assert segment(" \n ") == []


def test_invisible_characters_stay_inside_segments() -> None:
    doc = "Visit\u200b here\U000e0041. Next\u2060 one."
    joined = "".join(sep + t for sep, t in segment(doc))
    assert joined == doc


@given(
    st.lists(
        st.one_of(
            st.text(st.characters(codec="utf-8", exclude_categories=("Cs",)), max_size=8),
            st.sampled_from(["\n", " ", ". ", "# ", "- ", "```", "<!--", "-->", "1. ", *INVISIBLE]),
        ),
        max_size=40,
    ).map("".join)
)
def test_round_trip_property(doc: str) -> None:
    pieces = segment(doc)
    assert "".join(sep + t for sep, t in pieces) == doc.rstrip()
    assert all(t and not t[0].isspace() and not t[-1].isspace() for _, t in pieces)


ADVERSARIAL = {
    "skipped-boundaries": "x. y. " * 17_000,  # every boundary is skipped (lowercase next)
    "unclosed-comment": "<!--" * 25_000,
    "unclosed-fences": "```a" * 25_000,
    "punctuation": "." * 100_000,
    "list-markers": "1. " * 33_000,
}


@pytest.mark.parametrize("name", sorted(ADVERSARIAL))
def test_segmenter_is_fast_on_adversarial_100kb_input(name: str) -> None:
    """PLAN §12.2 fuzz/security row: no super-linear behavior on hostile input."""
    doc = ADVERSARIAL[name]
    assert len(doc) >= 99_000
    start = time.perf_counter()
    segment(doc)
    assert time.perf_counter() - start < 0.5
