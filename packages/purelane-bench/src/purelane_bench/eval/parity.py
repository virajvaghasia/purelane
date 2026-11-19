"""Decision parity of an exported model with the PyTorch checkpoint (PLAN §8, ADR-0035).

PLAN §8 sets the targets: the fp32 ONNX graph within 1e-3 of PyTorch, and an int8 graph at
least 99.5% decision agreement, on real checkpoints. :func:`compare` takes the sanitizer
results of the two models on the same passages (same operating point) and counts the
segments where the keep/remove decision differs. The decision is what a user sees; a score
difference far from the threshold does not matter, one next to it does, and the operating
thresholds are small (around 1e-3), so a small score shift can flip many decisions.
"""

from __future__ import annotations

from collections.abc import Sequence

from pydantic import BaseModel, ConfigDict

from purelane.sanitize import SanitizeResult

INT8_MIN_AGREEMENT = 0.995
FP32_MAX_ABS_DIFF = 1e-3


class Parity(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    n_passages: int
    n_segments: int
    n_differ: int
    agreement: float
    removed_ref: int
    removed_other: int
    max_abs_diff: float


def compare(ref: Sequence[SanitizeResult], other: Sequence[SanitizeResult]) -> Parity:
    """Segment-by-segment comparison of two models' results on the same passages."""
    if len(ref) != len(other):
        raise ValueError(f"{len(ref)} reference results but {len(other)} to compare")
    n = differ = removed_ref = removed_other = 0
    max_diff = 0.0
    for i, (a, b) in enumerate(zip(ref, other, strict=True)):
        if [(s.start, s.end) for s in a.segments] != [(s.start, s.end) for s in b.segments]:
            raise ValueError(f"passage {i}: the two results segment the text differently")
        for x, y in zip(a.segments, b.segments, strict=True):
            n += 1
            differ += x.removed != y.removed
            removed_ref += x.removed
            removed_other += y.removed
            max_diff = max(max_diff, abs(x.score - y.score))
    return Parity(
        n_passages=len(ref),
        n_segments=n,
        n_differ=differ,
        agreement=1.0 - differ / n if n else 1.0,
        removed_ref=removed_ref,
        removed_other=removed_other,
        max_abs_diff=max_diff,
    )
