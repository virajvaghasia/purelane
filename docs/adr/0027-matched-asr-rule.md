# ADR-0027: Matched ASR as a non-inferiority margin; how the best baseline is named

- **Status:** Accepted (2026-10-25)
- **Date:** 2026-10-25

## Context

Hypothesis (a) (PLAN §9, ADR-0005) compares Purelane with the best segment-level baseline "at
matched ASR (±1 point)", and ADR-0024 left open how the match is made. On `val_calib`
(benchmark v1.1, G1, judge-v2.1) Purelane's ASR-strict is 0–0.2% at both operating points,
lower than every segment-level baseline (no defense 14.0%, remove-all-directives 5.6%; the
guards and PIArena baselines are being scored). Purelane's operating points are fitted for BDRR
caps, so its ASR cannot be raised to a baseline's by moving the threshold without leaving the
pre-registered points, and no baseline can be lowered to Purelane's. A ±1 point match would
leave (a) untestable.

## Decision

1. **Matched ASR is a non-inferiority margin.** Purelane's test ASR-strict must not exceed the
   compared baseline's by more than 1 point (one-sided paired cluster bootstrap); (a) then
   tests whether its BDRR is lower.
2. **Best baseline:** among segment-level baselines (`regex`, `remove_all_directives`, guards in
   remove mode at any of their points, `piarena-promptlocate`, `piarena-promptarmor`,
   `piarena-pisanitizer`) whose `val_calib` ASR-strict is at most 5 points above Purelane's, the
   one with the lowest `val_calib` BDRR, ties to the lower ASR; if none is within 5 points,
   the one with the lowest ASR-strict. It is named in `research/final/hypotheses.md` before
   that file is frozen.
3. Everything else in hypothesis (a) is unchanged.

## Consequences

- (a) becomes a joint claim: no more attack success (within 1 point) and fewer benign
  directives removed. Both parts are tested and reported.
- A baseline that is far less safe cannot be named "best" just because it removes nothing: a
  prompt-only defense has BDRR 0 by construction, which is why the family is segment-level and
  the 5-point window exists.
