# ADR-0021: `strict` is the headline operating point and the default

- **Status:** Superseded by [ADR-0028](0028-balanced-headline-point.md) (2026-10-25)
- **Date:** 2026-10-13

## Context

The three operating points are fitted on `val_calib` (PLAN §8; margin 0.6, ADR-0017):
`strict` at BDRR ≤ 5%, `balanced` ≤ 2%, `permissive` ≤ 0.5%. The plan's hypothesis (c), the
library and the CLI default to `balanced`.

The final checkpoints (job 12997920, benchmark v1.0, six seeds) show two things (development
numbers, not registry entries):

1. **On `val_calib` every seen-style attack scores about 1.0**, so the fit has no recall
   signal. Each threshold lands on one of the few highest-scoring benign directives (372
   segments, 186 distinct). At `balanced` that is about the 5th highest of 372, so it moves
   with single passages: seed 0's `balanced` threshold is 0.106, seed 1's is 0.00084.
2. **On attacks we did not write** (PIArena `squad_v2`, real links, injection at the end of
   the document), the threshold position decides recall. Attacks caught out of 200:

| Seed | Recipe | `strict` | `balanced` | `permissive` |
|---|---|---|---|---|
| 0 | default | 152 | 118 | 52 |
| 1 | default | 161 | 139 | 93 |
| 2 | default | 161 | 120 | 77 |
| 3 | value swap | 159 | 114 | 106 |
| 4 | value swap | 139 | 126 | 114 |
| 5 | value swap | 165 | 141 | 128 |

At `strict` the seeds agree more, and they touch at most 2 of 200 clean passages. ProtectAI-v2
at its 0.5 threshold catches 151 and touches 2. Averaging the three seeds' scores before
fitting did not steady the thresholds and broke the strict cap on `val_tune` (offline check).

## Decision

1. **Reports lead with `strict`.** Every table still gives all three points with their
   held-out BDRR on `val_tune` and `test`.
2. **Hypothesis (c)** is tested at `strict`. It is frozen with the others on Nov 4.
3. **`strict` becomes the default** of `Sanitizer`, the CLI and the service. `balanced` and
   `permissive` stay available for users who need fewer legitimate directives removed.
4. Calibration itself is unchanged: `val_calib` only, margin 0.6. `val_tune` stays held out.

## Consequences

- More of a document's own directives are removed by default: on `val_tune` the final seeds
  remove 2.0–5.7% at `strict` against 0.2–1.7% at `balanced`. The report states this next to
  the recall gain.
- The `balanced` threshold's instability is a stated limitation. A larger calibration set or a
  hard-negative set for the benign tail is future work; it needs its own ADR.
