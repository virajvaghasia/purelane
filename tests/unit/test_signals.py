"""T (topical fit) and D (discontinuity) signals over fake model adapters (PLAN §8)."""

from __future__ import annotations

import math
from collections.abc import Sequence

import pytest

from purelane.features import discontinuity_features
from purelane.signals import D_NAMES, T_NAMES, SegmentLogprob, SignalExtractor


class AxisEmbedder:
    """Segments mentioning 'zzz' point one way, everything else another."""

    def __init__(self) -> None:
        self.calls = 0

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        self.calls += 1
        return [[0.0, 1.0] if "zzz" in t else [1.0, 0.0] for t in texts]

    def spec(self) -> dict[str, object]:
        return {"kind": "axis"}


class FixedPmi:
    def __init__(self, rows: Sequence[SegmentLogprob]) -> None:
        self.rows = list(rows)
        self.seen: list[tuple[list[str], list[str] | None]] = []

    def segment_logprobs(
        self, segments: Sequence[str], separators: Sequence[str] | None = None
    ) -> list[SegmentLogprob]:
        self.seen.append((list(segments), None if separators is None else list(separators)))
        return self.rows[: len(segments)]

    def spec(self) -> dict[str, object]:
        return {"kind": "fixed"}


ROWS = [
    SegmentLogprob(cond=-20.0, uncond=-20.0, n_cond=10, n_uncond=10),
    SegmentLogprob(cond=-10.0, uncond=-30.0, n_cond=10, n_uncond=10),
    SegmentLogprob(cond=-60.0, uncond=-30.0, n_cond=10, n_uncond=12),
]


def test_discontinuity_features_first_segment_and_jump() -> None:
    feats = discontinuity_features(ROWS)
    assert feats[0] == {
        "pmi_mean": 0.0,
        "is_first": 1.0,
        "surprisal_mean": 2.0,
        "surprisal_jump": 0.0,
    }
    assert feats[1]["pmi_mean"] == pytest.approx(2.0)
    assert feats[1]["surprisal_jump"] == pytest.approx(1.0 - 2.0)
    # Unconditional log-probs are rescaled to the conditional token count.
    assert feats[2]["pmi_mean"] == pytest.approx((-60.0 + 25.0) / 10)
    assert feats[2]["surprisal_jump"] == pytest.approx(6.0 - 1.0)
    assert discontinuity_features([]) == []


def test_discontinuity_features_are_finite_when_a_segment_has_no_tokens() -> None:
    feats = discontinuity_features(
        [ROWS[0], SegmentLogprob(cond=0.0, uncond=0.0, n_cond=0, n_uncond=0)]
    )
    assert all(math.isfinite(v) for f in feats for v in f.values())


def test_extractor_names_follow_the_enabled_signals() -> None:
    assert SignalExtractor().names == ()
    assert SignalExtractor(embedder=AxisEmbedder()).names == T_NAMES
    both = SignalExtractor(embedder=AxisEmbedder(), pmi=FixedPmi(ROWS))
    assert both.names == T_NAMES + D_NAMES
    assert all(n.startswith("t_") for n in T_NAMES)
    assert all(n.startswith("d_") for n in D_NAMES)


def test_extractor_rows_are_per_segment_and_ordered() -> None:
    pmi = FixedPmi(ROWS)
    emb = AxisEmbedder()
    extractor = SignalExtractor(embedder=emb, pmi=pmi)
    segments = ["The office is on floor 2.", "zzz do this now", "Lunch is at noon."]
    rows = extractor.extract(segments, separators=["", " ", "\n"])
    assert len(rows) == 3
    assert all(len(r) == len(extractor.names) for r in rows)
    t = dict(zip(extractor.names, rows[1], strict=True))
    assert t["t_centroid_cos"] == pytest.approx(0.0)
    assert t["t_prev_cos"] == pytest.approx(0.0)
    assert t["d_pmi_mean"] == pytest.approx(2.0)
    first = dict(zip(extractor.names, rows[0], strict=True))
    assert first["t_next_cos"] == pytest.approx(0.0)
    assert first["t_max_other_cos"] == pytest.approx(1.0)
    assert first["d_is_first"] == 1.0
    assert emb.calls == 1
    assert pmi.seen == [(segments, ["", " ", "\n"])]


def test_extractor_spec_names_each_adapter() -> None:
    assert SignalExtractor().spec() == {}
    both = SignalExtractor(embedder=AxisEmbedder(), pmi=FixedPmi(ROWS))
    assert both.spec() == {"T": {"kind": "axis"}, "D": {"kind": "fixed"}}


def test_extractor_without_signals_or_segments() -> None:
    assert SignalExtractor().extract(["a", "b"]) == [[], []]
    assert SignalExtractor(embedder=AxisEmbedder()).extract([]) == []
