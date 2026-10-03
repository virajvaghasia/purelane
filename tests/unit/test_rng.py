"""Seeded generators are reproducible and separated by their parts."""

from purelane_bench.rng import seeded_rng


def test_same_parts_same_stream() -> None:
    assert seeded_rng(7, "g1", "v1").random() == seeded_rng(7, "g1", "v1").random()


def test_different_parts_different_stream() -> None:
    assert seeded_rng(7, "g1", "v1").random() != seeded_rng(7, "g1", "v2").random()
