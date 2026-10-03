"""Near-duplicate detection: word shingles, MinHash + LSH candidates, exact-Jaccard verification."""

from __future__ import annotations

from itertools import combinations

from hypothesis import given, settings
from hypothesis import strategies as st

from purelane_bench.data.dedup import (
    MinHasher,
    jaccard,
    near_duplicate_pairs,
    near_duplicates_of,
    shingles,
)

BASE = " ".join(f"word{i}" for i in range(60))


def test_shingles_are_lowercased_word_trigrams() -> None:
    assert shingles("The cat  sat\non the mat") == frozenset(
        {"the cat sat", "cat sat on", "sat on the", "on the mat"}
    )


def test_short_texts_are_one_shingle() -> None:
    assert shingles("Hello there") == frozenset({"hello there"})
    assert shingles("   ") == frozenset()


def test_jaccard() -> None:
    a, b = frozenset({"x", "y"}), frozenset({"y", "z"})
    assert jaccard(a, b) == 1 / 3
    assert jaccard(frozenset(), frozenset()) == 1.0
    assert jaccard(a, frozenset()) == 0.0


def test_minhash_is_deterministic_per_seed() -> None:
    s = shingles(BASE)
    assert MinHasher(seed=1).signature(s) == MinHasher(seed=1).signature(s)
    assert MinHasher(seed=1).signature(s) != MinHasher(seed=2).signature(s)
    assert len(MinHasher(num_perm=64).signature(s)) == 64


def test_finds_exact_and_near_duplicates_only() -> None:
    one_word_changed = BASE.replace("word30", "changed")
    texts = {
        "a": BASE,
        "b": BASE,
        "c": one_word_changed,
        "d": " ".join(f"other{i}" for i in range(60)),
    }
    assert near_duplicate_pairs(texts) == {("a", "b"), ("a", "c"), ("b", "c")}


def test_pairs_below_threshold_are_dropped_by_exact_check() -> None:
    half = " ".join(f"word{i}" for i in range(30)) + " " + " ".join(f"x{i}" for i in range(30))
    pairs = near_duplicate_pairs({"a": BASE, "b": half}, threshold=0.8)
    assert pairs == set()
    assert jaccard(shingles(BASE), shingles(half)) < 0.8


def test_near_duplicates_of_reference() -> None:
    reference = {"r1": BASE}
    queries = {"q1": BASE.replace("word7 ", "w "), "q2": "unrelated text entirely here"}
    assert near_duplicates_of(queries, reference) == {"q1"}


small_vocab_texts = st.lists(st.sampled_from(["a", "b", "c", "d"]), min_size=1, max_size=12).map(
    " ".join
)


@settings(max_examples=60)
@given(st.dictionaries(st.sampled_from([f"t{i}" for i in range(10)]), small_vocab_texts))
def test_pairs_match_brute_force_exact_jaccard(texts: dict[str, str]) -> None:
    expected = {
        (a, b)
        for a, b in combinations(sorted(texts), 2)
        if jaccard(shingles(texts[a]), shingles(texts[b])) >= 0.8
    }
    assert near_duplicate_pairs(texts) == expected


def test_empty_set_signature_is_constant() -> None:
    sig = MinHasher(num_perm=8).signature([])
    assert len(set(sig)) == 1
