# ADR-0017: Fit operating points below their BDRR cap (calibration margin)

- **Status:** Accepted (2026-10-12)
- **Date:** 2026-10-11

## Context

PLAN §8 defines each operating point as "maximum recall with BDRR <= cap" (strict 5%,
balanced 2%, permissive 0.5%), fitted on `val_calib`. `choose_operating_points` picks the
highest threshold whose `val_calib` BDRR is within the cap, so every threshold sits on the
boundary. On unseen data that is a winner's curse: BDRR lands above the cap about as often as
below it. `val_calib` holds only 270 distinct benign directives from 56 clusters (the 370
rows are v1/v2 duplicates), so one cluster moves the estimate a lot.

Measured on Oct 10 with three seeds (`ckpt/seeds1/3-5`, strict point, per-segment scores in
`runs/train/scores`): held-out BDRR was 7-9% on `val_tune` and 7-14% on `recipe_dev`, against
the 5% cap. Training-side fixes did not help: directive loss weights 3 and 10 (`dw1`) and
masking links, numbers and codes (`mv1`) left strict BDRR at 5-9% on `val_tune`, and masking
halved human-written (H2) recall.

Fitting at a fraction of the cap, offline on the same saved scores (cap shown is the
`val_calib` fit; mean of three seeds; recipe_dev BDRR counts distinct directives):

| fitted at | val_tune BDRR | val_tune recall | recipe_dev BDRR | recipe_dev recall |
|---|---|---|---|---|
| 5% (current) | 7.2% | 1.00 | 11.3% | 0.978 |
| 3% (0.6 x cap) | 4.9% | 1.00 | 7.1% | 0.972 |
| 2% (0.4 x cap) | 3.5% | 1.00 | 5.4% | 0.959 |

The margin is chosen on `val_tune`, not `recipe_dev`, and the test set is untouched.

## Decision

1. `choose_operating_points` takes `margin` (default 1.0, no change for callers that do not
   pass it). `calibrate` and `purelane-bench calibrate --margin` default to
   `CALIBRATION_MARGIN = 0.6`, so each threshold is fitted at 0.6 x its cap. The margin is
   recorded in `calibration.json`.
2. The caps stay the reported guarantees (strict 5% ...). The margin only moves where the
   threshold is fitted.
3. The margin is fixed here, before pre-registration (Nov 4), and is not tuned on the test
   set. Reports state the margin and the held-out BDRR next to every operating point.

## Consequences

- Strict recall falls slightly; H2 recall at strict was 0.89 -> 0.86 per seed at 0.6.
- BDRR on `recipe_dev` can still exceed the cap; that split has 154 distinct directives from
  29 clusters, so its BDRR is noisy. The report says so.
- Seeds averaged into one score raised H2 recall at strict from 0.82-0.89 per seed to
  0.94-0.98 at the same BDRR (offline). Whether to ship a seed ensemble is a separate
  decision (three encoders on CPU).
