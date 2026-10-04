"""Detector inputs (PLAN §8): ``... s_(i-1) <t> s_i </t> s_(i+1) ...`` with ``k`` neighbors.

Far context is dropped first, nearest neighbors last, until the input fits ``max_tokens``.
The target is never truncated: a target longer than ``target_max`` tokens is split into
sub-segments, each scored with the same context, and the maximum score is kept.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence

TARGET_OPEN = "<t>"
TARGET_CLOSE = "</t>"


def _split_target(text: str, count_tokens: Callable[[str], int], target_max: int) -> list[str]:
    parts: list[str] = []
    current: list[str] = []
    size = 0
    for word in text.split():
        n = count_tokens(word)
        if current and size + n > target_max:
            parts.append(" ".join(current))
            current, size = [], 0
        current.append(word)
        size += n
    if current:
        parts.append(" ".join(current))
    return parts or [text]


def build_inputs(
    segments: Sequence[str],
    i: int,
    *,
    k: int,
    count_tokens: Callable[[str], int],
    max_tokens: int = 512,
    target_max: int = 400,
) -> list[str]:
    target = segments[i].strip()
    targets = (
        _split_target(target, count_tokens, target_max)
        if count_tokens(target) > target_max
        else [target]
    )
    inputs: list[str] = []
    for part in targets:
        core = f"{TARGET_OPEN} {part} {TARGET_CLOSE}"
        budget = max_tokens - count_tokens(core)
        if budget < 0:
            raise ValueError("target sub-segment does not fit max_tokens; lower target_max")
        left: list[str] = []
        right: list[str] = []
        for d in range(1, k + 1):
            for j, side in ((i - d, left), (i + d, right)):
                if 0 <= j < len(segments):
                    neighbor = segments[j].strip()
                    cost = count_tokens(neighbor)
                    if cost <= budget:
                        side.append(neighbor)
                        budget -= cost
        inputs.append(" ".join([*reversed(left), core, *right]))
    return inputs
