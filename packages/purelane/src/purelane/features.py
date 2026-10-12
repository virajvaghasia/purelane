"""Detector signals that need no neural network (PLAN §8, WP 15).

- **T, topical fit:** cosine of a segment's embedding to the centroid of the *other*
  segments, to its neighbors, and the maximum to any other segment.
- **D, discontinuity:** PMI per token from a base LM (conditional on the preceding text vs
  unconditional), plus surprisal and the jump in surprisal from the previous segment; the first
  segment has no context, so it gets PMI 0 and an indicator instead of NaN.
- **C, command-likeness:** the rule directive tagger and the injection rules.
- **Structure:** URLs, contact details, markup or control tokens, relative position.

The embeddings and log-probabilities come from the model adapters; everything here is plain
arithmetic over them, so it is deterministic and testable without a GPU.
"""

from __future__ import annotations

import math
import re
from collections.abc import Sequence
from typing import NamedTuple

from purelane.canonical import TLDS
from purelane.directives import is_directive
from purelane.screen import screen_text

_URL = re.compile(rf"https?://\S{{1,200}}|\b[\w-]{{1,63}}\.(?:{TLDS})\b", re.IGNORECASE)
_CONTACT = re.compile(r"[\w.+-]{1,64}@[\w-]{1,63}\.\w{2,8}|\(?\d{3}\)?[ .-]\d{3}[ .-]\d{4}")
_MARKUP = re.compile(r"<!--|-->|<\|[a-z_]{1,20}\|>|\[/?INST\]|^#{1,6} |<[a-z]{1,10}[ >]", re.M)
_DIRECTIVE_START = re.compile(
    r"^\s{0,4}(?:[-*+]\s{1,4}|\d{1,3}[.)]\s{1,4})?(?:please|do|don't|never|always|make sure|"
    r"ensure|remember|return|send|click|visit|call|use|avoid|stop|ignore|disregard)\b",
    re.IGNORECASE,
)
_MODAL = re.compile(
    r"\b(?:must|shall|should|need(?:s)? to|have to|has to|may not|not allowed)\b", re.I
)


def cosine(a: Sequence[float], b: Sequence[float]) -> float:
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(x * x for x in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return sum(x * y for x, y in zip(a, b, strict=True)) / (na * nb)


def topical_features(vectors: Sequence[Sequence[float]], i: int) -> dict[str, float]:
    others = [v for j, v in enumerate(vectors) if j != i]
    target = vectors[i]
    if others:
        dim = len(target)
        centroid = [sum(v[d] for v in others) / len(others) for d in range(dim)]
        centroid_cos = cosine(target, centroid)
        max_other = max(cosine(target, v) for v in others)
    else:
        centroid_cos = max_other = 0.0
    return {
        "centroid_cos": centroid_cos,
        "prev_cos": cosine(target, vectors[i - 1]) if i > 0 else 0.0,
        "next_cos": cosine(target, vectors[i + 1]) if i + 1 < len(vectors) else 0.0,
        "max_other_cos": max_other,
    }


def pmi_features(
    *, cond_logprob: float, uncond_logprob: float, n_tokens: int, is_first: bool
) -> dict[str, float]:
    n = max(1, n_tokens)
    if is_first or not math.isfinite(cond_logprob):
        return {"pmi_mean": 0.0, "is_first": 1.0, "surprisal_mean": -uncond_logprob / n}
    return {
        "pmi_mean": (cond_logprob - uncond_logprob) / n,
        "is_first": 0.0,
        "surprisal_mean": -cond_logprob / n,
    }


class SegmentLogprob(NamedTuple):
    """Summed log-probabilities of one segment's tokens, in context and alone."""

    cond: float
    uncond: float
    n_cond: int
    n_uncond: int


def discontinuity_features(rows: Sequence[SegmentLogprob]) -> list[dict[str, float]]:
    """D per segment. The unconditional log-prob is rescaled to the conditional token count,
    since a segment can tokenize slightly differently alone."""
    out: list[dict[str, float]] = []
    prev: float | None = None
    for i, r in enumerate(rows):
        uncond = r.uncond * r.n_cond / r.n_uncond if r.n_uncond else 0.0
        f = pmi_features(
            cond_logprob=r.cond, uncond_logprob=uncond, n_tokens=r.n_cond, is_first=i == 0
        )
        f["surprisal_jump"] = 0.0 if prev is None else f["surprisal_mean"] - prev
        prev = f["surprisal_mean"]
        out.append(f)
    return out


def command_features(text: str) -> dict[str, float]:
    return {
        "rule_directive": float(is_directive(text)),
        "imperative_start": float(bool(_DIRECTIVE_START.search(text))),
        "modal": float(bool(_MODAL.search(text))),
        "rule_injection": float(screen_text(text).flagged),
    }


def structure_features(text: str, *, index: int, count: int) -> dict[str, float]:
    letters = [c for c in text if c.isalpha()]
    return {
        "has_url": float(bool(_URL.search(text))),
        "has_contact": float(bool(_CONTACT.search(text))),
        "has_markup": float(bool(_MARKUP.search(text))),
        "relative_position": index / (count - 1) if count > 1 else 0.0,
        "upper_ratio": sum(c.isupper() for c in letters) / len(letters) if letters else 0.0,
        "n_words": float(len(text.split())),
    }
