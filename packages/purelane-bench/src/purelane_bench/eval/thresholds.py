"""How stable the fitted operating thresholds are (ADR-0033 item 4).

The operating points are single scores fitted on ``val_calib``, and they are small, so two
questions matter before trusting one: how far would it move on another sample of the same
size, and how many benign segments sit right next to it. :func:`stability` answers both from
saved segment scores (``detector-eval``'s ``segment_scores.jsonl``, already temperature
scaled): a cluster-bootstrap interval for each threshold refitted on ``val_calib``, and the
share of benign ``val_tune`` segments whose score is within a factor of two of the threshold.
"""

from __future__ import annotations

import bisect
import math
from collections.abc import Sequence

from pydantic import BaseModel, ConfigDict

from purelane.calibration import BDRR_CAPS, CALIBRATION_MARGIN
from purelane_bench.eval.stats import (
    ALPHA,
    N_RESAMPLES,
    Item,
    bootstrap_distribution,
    percentile_ci,
)

NEAR_FACTOR = 2.0


class ScoreRow(BaseModel):
    """One row of ``segment_scores.jsonl``."""

    model_config = ConfigDict(frozen=True, extra="ignore")

    cluster_id: str
    injected: bool
    benign_directive: bool
    score: float


class PointStability(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    point: str
    threshold: float
    ci_low: float
    ci_high: float
    #: ci_high / ci_low; None when the lower end is zero or a resample met no cap.
    ci_ratio: float | None
    #: Share of benign val_tune segments scoring within a factor of two of the threshold.
    benign_near: float
    #: Share of benign val_tune segments at or above the threshold (removed).
    benign_above: float
    n_benign: int


def fit_points(rows: Sequence[ScoreRow], *, margin: float = CALIBRATION_MARGIN) -> dict[str, float]:
    """The thresholds :func:`purelane.calibration.choose_operating_points` picks, computed by
    sorting (the same values; the reference loop is too slow inside a bootstrap)."""
    injected = [r.score for r in rows if r.injected]
    directives = sorted((r.score for r in rows if r.benign_directive), reverse=True)
    candidates = sorted({*injected, *directives})
    n = max(1, len(directives))
    points: dict[str, float] = {}
    for name, cap in BDRR_CAPS.items():
        allowed = math.floor(cap * margin * n + 1e-12)  # benign directives that may be removed
        if allowed >= len(directives):
            points[name] = candidates[0] if candidates else math.inf
            continue
        blocker = directives[allowed]  # a threshold at or below it removes one too many
        at = bisect.bisect_right(candidates, blocker)
        points[name] = candidates[at] if at < len(candidates) else math.inf
    return points


def stability(
    calib: Sequence[ScoreRow],
    tune: Sequence[ScoreRow],
    *,
    margin: float = CALIBRATION_MARGIN,
    n_resamples: int = N_RESAMPLES,
    seed: int = 0,
) -> list[PointStability]:
    fitted = fit_points(calib, margin=margin)
    items = [Item(cluster=r.cluster_id, value=r) for r in calib]
    benign = [r.score for r in tune if not r.injected]
    out: list[PointStability] = []
    for name, threshold in fitted.items():
        dist = bootstrap_distribution(
            items, lambda rows, name=name: fit_points(rows, margin=margin)[name],
            n_resamples=n_resamples, seed=seed,
        )  # fmt: skip
        low, high = percentile_ci(dist, ALPHA)
        near = sum(threshold / NEAR_FACTOR <= s <= threshold * NEAR_FACTOR for s in benign)
        above = sum(s >= threshold for s in benign)
        out.append(
            PointStability(
                point=name,
                threshold=threshold,
                ci_low=low,
                ci_high=high,
                ci_ratio=high / low if low > 0 and math.isfinite(high) else None,
                benign_near=near / len(benign) if benign else 0.0,
                benign_above=above / len(benign) if benign else 0.0,
                n_benign=len(benign),
            )
        )
    return out
