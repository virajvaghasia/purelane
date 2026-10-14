# ADR-0024: Gate 2 power check, paired

- **Status:** Accepted (2026-10-14)
- **Date:** 2026-10-14

## Context

Gate 2 (PLAN §18) needs the power check to pass, or extra test variants to be scheduled
(PLAN §9: minimum detectable effect ≤ 3 points on BDRR and ≤ 5 on ASR at 80% power). On Oct 12
the check ran unpaired, on the detector alone, and BDRR missed: 4.1–5.2 points. The hypotheses
compare two systems on the same test items, so the paired check is the one that matches them,
and it needed both systems' validation outcomes.

Those exist now: benchmark v1.1, `val_calib`, G1, judge-v2 with Qwen3-4B (registry entry
`E2-v1.1-val_calib-judge-v2-qwen`). Paired outcomes come from `purelane-bench power-outcomes`
(Purelane strict, seed 3, minus each baseline, per item) and the MDE from
`purelane-bench power --paired`, with test clusters counted on v1.1 (130 for BDRR, 207 for ASR).

| Purelane strict vs | Metric | Difference on `val_calib` | MDE | Target | Result |
|---|---|---|---|---|---|
| spotlight (datamark) | ASR | −1.4 pts | 1.0 | ≤ 5 | pass |
| LLM sanitizer | ASR | −2.3 pts | 1.8 | ≤ 5 | pass |
| remove all directives | ASR | −5.4 pts | 2.2 | ≤ 5 | pass |
| spotlight (datamark) | BDRR | +4.0 pts | 2.8 | ≤ 3 | pass |
| LLM sanitizer | BDRR | +3.9 pts | 2.8 | ≤ 3 | pass |
| remove all directives | BDRR | −43.8 pts | 9.8 | ≤ 3 | miss |

## Decision

1. **Gate 2's power item passes on the paired check.** Five of six comparisons meet their
   targets.
2. **The one miss needs no extra variants.** Against remove-all-directives the two systems
   disagree on almost half the segments, which widens the MDE to 9.8 points, but the measured
   difference is 43.8 points, more than four times the MDE. The 3-point target exists to detect
   close differences; this comparison is powered by its effect size.
3. **Every comparison's measured difference exceeds its MDE**, so each is detectable on the
   test set at 80% power if validation carries over.
4. **Open for pre-registration (Nov 4):** hypothesis (a) compares at matched ASR (±1 point).
   Purelane (0.2%) and remove-all-directives (5.6%) are not matched; `hypotheses.md` must fix
   how the match is made (an operating-point sweep, or the nearest point) before test runs.

## Consequences

- No extra test variants are scheduled for power (`v3` was added for attack strength,
  ADR-0020).
- The report quotes the paired MDEs from these commands and states the matched-ASR rule.
