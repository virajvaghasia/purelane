# ADR-0028: `balanced` is the headline operating point and the default

- **Status:** Accepted (2026-10-25)
- **Date:** 2026-10-25
- **Supersedes:** ADR-0021

## Context

ADR-0021 made `strict` the headline point and the default, because on attacks we did not write
(PIArena `squad_v2`) `strict` caught more and its threshold varied less across seeds.

The baselines are now scored on `val_calib` with equal tuning (benchmark v1.1, G1, Qwen judge,
judge-v2.1; registry `E2-v1.1-val_calib-judge-v2.1-qwen`, `-guards-qwen`, `-piarena-qwen`). The
best segment-level baseline by the ADR-0027 rule is ProtectAI-v2 in remove mode at its fitted
`strict` threshold:

| System | ASR-strict | BDRR |
|---|---|---|
| Purelane `strict`, seeds 3–5 | 0.0–0.2% | 3.8–4.2% |
| Purelane `balanced`, seeds 3–5 | 0.2% | 1.6–2.0% |
| `guard-protectai-v2-remove-strict` | 1.6% | 2.8% |

At `strict` Purelane removes more benign directives than this baseline, so the operating point
that keeps a document's own instructions is `balanced`, at no loss of ASR on validation. G2 shows
the same pattern. On NotInject (development runs) `balanced` also flags fewer benign prompts
(3.2–10.3% against 12.1–19.8%).

This choice uses validation results only. No test result has been seen.

## Decision

1. **Reports lead with `balanced`.** Every table still gives all three points.
2. **Hypotheses (a), (b) and (c)** are tested at `balanced` (`research/final/hypotheses.md`).
3. **`balanced` becomes the default** of `Sanitizer`, the CLI, the service and the bench
   commands that take a point (`behavioral`, `notinject`, `power`).
4. Calibration is unchanged: `val_calib` only, margin 0.6 (ADR-0017).

## Consequences

- Fewer attacks we did not write are caught by default: on PIArena `squad_v2` the value-swap
  seeds catch 114–141 of 200 at `balanced` against 139–165 at `strict` (ADR-0021 table). The
  report states this next to the BDRR gain, and `strict` stays one argument away.
- The `balanced` threshold moves more between seeds (ADR-0021, item 1). The report gives the
  per-seed thresholds and results, and the hypotheses average over seeds.
