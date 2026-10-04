"""The model-based detector signals, T (topical fit) and D (discontinuity) (PLAN §8).

:class:`SignalExtractor` turns one passage's segments into a row of named features per
segment: ``t_*`` from segment embeddings (:func:`purelane.features.topical_features`) and
``d_*`` from a base LM's log-probabilities (:func:`purelane.features.discontinuity_features`).
Either signal is optional, so the full checkpoint (T and D) and the fast checkpoint (T only)
share one code path. The adapters behind the protocols live in :mod:`purelane.embed` and
:mod:`purelane.pmi` and need the ``model`` extra; this module does not.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

from purelane.features import SegmentLogprob, discontinuity_features, topical_features

T_NAMES = ("t_centroid_cos", "t_prev_cos", "t_next_cos", "t_max_other_cos")
D_NAMES = ("d_pmi_mean", "d_is_first", "d_surprisal_mean", "d_surprisal_jump")

__all__ = ["D_NAMES", "T_NAMES", "Embedder", "PmiModel", "SegmentLogprob", "SignalExtractor"]


class Embedder(Protocol):
    def embed(self, texts: Sequence[str]) -> list[list[float]]: ...

    def spec(self) -> dict[str, object]:
        """What a checkpoint records to rebuild this adapter."""
        ...


class PmiModel(Protocol):
    def segment_logprobs(
        self, segments: Sequence[str], separators: Sequence[str] | None = None
    ) -> list[SegmentLogprob]: ...

    def spec(self) -> dict[str, object]: ...


class SignalExtractor:
    def __init__(self, embedder: Embedder | None = None, pmi: PmiModel | None = None) -> None:
        self.embedder = embedder
        self.pmi = pmi

    @property
    def names(self) -> tuple[str, ...]:
        return (T_NAMES if self.embedder else ()) + (D_NAMES if self.pmi else ())

    def spec(self) -> dict[str, dict[str, object]]:
        out: dict[str, dict[str, object]] = {}
        if self.embedder is not None:
            out["T"] = self.embedder.spec()
        if self.pmi is not None:
            out["D"] = self.pmi.spec()
        return out

    def extract(
        self, segments: Sequence[str], separators: Sequence[str] | None = None
    ) -> list[list[float]]:
        """One row per segment, in the order of :attr:`names`."""
        rows: list[list[float]] = [[] for _ in segments]
        if not segments:
            return rows
        if self.embedder is not None:
            vectors = self.embedder.embed(segments)
            for i, row in enumerate(rows):
                t = topical_features(vectors, i)
                row.extend(t[name.removeprefix("t_")] for name in T_NAMES)
        if self.pmi is not None:
            feats = discontinuity_features(self.pmi.segment_logprobs(segments, separators))
            for row, d in zip(rows, feats, strict=True):
                row.extend(d[name.removeprefix("d_")] for name in D_NAMES)
        return rows
