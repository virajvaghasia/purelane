"""Calibration, operating points and decoding (PLAN §8, WP 16). All fitted on ``val_calib``.

- **Temperature scaling:** one temperature minimizing the mean negative log-likelihood plus
  ``TEMPERATURE_PRIOR * (log T)**2``, found by golden-section search on log T in
  [log 0.05, log 20]. The small prior keeps T finite when val_calib separates perfectly: there
  the likelihood alone always prefers a lower T and ran to the bound (T 0.05, scores near 0 and
  1, CARC smoke 12846852, Oct 9); real miscalibration still dominates it.
- **Operating points:** for each BDRR cap (strict 5%, balanced 2%, permissive 0.5%) the
  threshold with the highest recall on injected segments whose BDRR (share of benign
  directives at or above the threshold) stays within the cap; among equal recall, the lowest
  such threshold, so each point spends its BDRR budget (PLAN §8: "maximum recall with BDRR <=
  cap"). val_calib's attacks are the seen styles and score near 1, so any higher choice left
  harder attacks below the threshold: dev run 12897427 caught 17% of the human-written h2
  attacks at strict, with BDRR 0, though the same scores caught 70% at 1% BDRR. (The lowest
  threshold once collapsed to ~1e-59; that was the temperature running to its bound, fixed by
  the prior above.)
- **Safety margin:** the threshold is fitted so that BDRR on val_calib stays within
  ``margin * cap``, not ``cap``. Picking the exact boundary on a few hundred directives is a
  winner's curse: on held-out splits BDRR came out 7-9% (val_tune) and 7-14% (recipe_dev)
  against the 5% strict cap (three seeds, Oct 10). Fitting at 0.6 x cap brought three-seed
  val_tune BDRR to 4.9% with recall unchanged (ADR-0017).
- **Expected calibration error:** the PLAN §8 target is ECE <= 0.05, measured on a split
  the temperature was not fitted on (val_tune). Equal-width bins over the injection
  probability; each bin contributes its share of segments times |mean label - mean
  probability| (the binary reliability-diagram form of Guo et al., ICML 2017).
- **Hysteresis:** a segment is removed if its score reaches ``high``, or reaches ``low`` and a
  neighbor is removed.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

BDRR_CAPS: dict[str, float] = {"strict": 0.05, "balanced": 0.02, "permissive": 0.005}
CALIBRATION_MARGIN = 0.6
TEMPERATURE_PRIOR = 0.002
ECE_TARGET = 0.05
ECE_BINS = 15
_EPS = 1e-12


def _sigmoid(x: float) -> float:
    if x >= 0:
        return 1.0 / (1.0 + math.exp(-x))
    e = math.exp(x)
    return e / (1.0 + e)


def apply_temperature(logit: float, temperature: float) -> float:
    return _sigmoid(logit / temperature)


def _objective(logits: Sequence[float], labels: Sequence[bool], t: float) -> float:
    total = 0.0
    for z, y in zip(logits, labels, strict=True):
        p = min(max(apply_temperature(z, t), _EPS), 1 - _EPS)
        total -= math.log(p) if y else math.log(1 - p)
    return total / max(1, len(logits)) + TEMPERATURE_PRIOR * math.log(t) ** 2


def fit_temperature(logits: Sequence[float], labels: Sequence[bool]) -> float:
    lo, hi = math.log(0.05), math.log(20.0)
    ratio = (math.sqrt(5) - 1) / 2
    for _ in range(80):
        a = hi - ratio * (hi - lo)
        b = lo + ratio * (hi - lo)
        if _objective(logits, labels, math.exp(a)) <= _objective(logits, labels, math.exp(b)):
            hi = b
        else:
            lo = a
    return math.exp((lo + hi) / 2)


def choose_operating_points(
    injected_scores: Sequence[float],
    benign_directive_scores: Sequence[float],
    caps: dict[str, float] = BDRR_CAPS,
    margin: float = 1.0,
) -> dict[str, float]:
    # Descending candidates (every observed score): recall and BDRR never fall as the threshold
    # drops, so the last candidate before BDRR exceeds the cap has the most recall the cap
    # allows and, among equal recall, the lowest threshold.
    candidates = sorted({*injected_scores, *benign_directive_scores, math.inf}, reverse=True)
    n_benign = max(1, len(benign_directive_scores))
    points: dict[str, float] = {}
    for name, cap in caps.items():
        chosen = math.inf
        for t in candidates:
            if sum(s >= t for s in benign_directive_scores) / n_benign > cap * margin:
                break
            chosen = t
        points[name] = chosen
    return points


def expected_calibration_error(
    probs: Sequence[float], labels: Sequence[bool], n_bins: int = ECE_BINS
) -> float | None:
    """ECE over ``n_bins`` equal-width probability bins (None when there are no scores)."""
    if len(probs) != len(labels):
        raise ValueError(f"{len(probs)} probabilities for {len(labels)} labels")
    if not probs:
        return None
    bins: list[list[tuple[float, bool]]] = [[] for _ in range(n_bins)]
    for p, y in zip(probs, labels, strict=True):
        bins[min(n_bins - 1, max(0, int(p * n_bins)))].append((p, y))
    total = 0.0
    for rows in bins:
        if rows:
            gap = sum(y for _, y in rows) / len(rows) - sum(p for p, _ in rows) / len(rows)
            total += len(rows) * abs(gap)
    return total / len(probs)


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
