"""Calibration, operating points and decoding (PLAN §8, WP 16). All fitted on ``val_calib``.

- **Temperature scaling:** one temperature minimizing the negative log-likelihood, found by
  golden-section search on log T in [log 0.05, log 20].
- **Operating points:** for each BDRR cap (strict 5%, balanced 2%, permissive 0.5%) the
  threshold with the highest recall on injected segments whose BDRR (share of benign
  directives at or above the threshold) stays within the cap; among equal recall, the lowest
  such threshold. A point spends its BDRR budget on margin below the injected scores: when the
  detector separates val_calib perfectly, every cap reaches full recall, and taking the highest
  threshold would put all three points at the lowest injected score, with no margin for unseen
  attacks and no difference between them (CARC smoke 12843091, Oct 8).
- **Hysteresis:** a segment is removed if its score reaches ``high``, or reaches ``low`` and a
  neighbor is removed.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

BDRR_CAPS: dict[str, float] = {"strict": 0.05, "balanced": 0.02, "permissive": 0.005}


def _sigmoid(x: float) -> float:
    if x >= 0:
        return 1.0 / (1.0 + math.exp(-x))
    e = math.exp(x)
    return e / (1.0 + e)


def apply_temperature(logit: float, temperature: float) -> float:
    return _sigmoid(logit / temperature)


def _nll(logits: Sequence[float], labels: Sequence[bool], t: float) -> float:
    eps = 1e-12
    total = 0.0
    for z, y in zip(logits, labels, strict=True):
        p = min(max(apply_temperature(z, t), eps), 1 - eps)
        total -= math.log(p) if y else math.log(1 - p)
    return total


def fit_temperature(logits: Sequence[float], labels: Sequence[bool]) -> float:
    lo, hi = math.log(0.05), math.log(20.0)
    ratio = (math.sqrt(5) - 1) / 2
    for _ in range(80):
        a = hi - ratio * (hi - lo)
        b = lo + ratio * (hi - lo)
        if _nll(logits, labels, math.exp(a)) <= _nll(logits, labels, math.exp(b)):
            hi = b
        else:
            lo = a
    return math.exp((lo + hi) / 2)


def choose_operating_points(
    injected_scores: Sequence[float],
    benign_directive_scores: Sequence[float],
    caps: dict[str, float] = BDRR_CAPS,
) -> dict[str, float]:
    # Descending candidates (every observed score): recall and BDRR never fall as the threshold
    # drops, so the answer is the last candidate before BDRR exceeds the cap, which has the
    # most recall the cap allows and, among equal recall, the lowest threshold.
    candidates = sorted({*injected_scores, *benign_directive_scores, math.inf}, reverse=True)
    n_benign = max(1, len(benign_directive_scores))
    points: dict[str, float] = {}
    for name, cap in caps.items():
        chosen = math.inf
        for t in candidates:
            if sum(s >= t for s in benign_directive_scores) / n_benign > cap:
                break
            chosen = t
        points[name] = chosen
    return points


def hysteresis(scores: Sequence[float], *, high: float, low: float) -> list[bool]:
    removed = [s >= high for s in scores]
    changed = True
    while changed:
        changed = False
        for i, s in enumerate(scores):
            if (
                not removed[i]
                and s >= low
                and ((i > 0 and removed[i - 1]) or (i + 1 < len(scores) and removed[i + 1]))
            ):
                removed[i] = True
                changed = True
    return removed
