# Pre-registration: hypotheses, systems and tests (Gate 3)

- **Status:** FROZEN. Nothing in this file changes after any test result is seen; a later
  change needs an ADR that says what it would have changed.
- **Frozen on:** 2026-10-27, by the commit that sets this line. Freeze point (owner,
  2026-10-25): after the ADR-0029 outcome, the augmented checkpoints' `val_calib` Tier-0 run
  and the re-checked best baseline. No test-split result was seen before it.
- **Follows:** PLAN §9 and ADR-0005 (metrics, hypotheses, statistics), ADR-0010 (baseline
  fidelity), ADR-0017 (calibration margin), ADR-0024 (paired power), ADR-0025 (judge-v2.1),
  ADR-0026 (one owner, one annotator), ADR-0027 (matched ASR), ADR-0028 (`balanced` is the
  headline point; supersedes ADR-0021), ADR-0029 (training augmentation; it ships),
  ADR-0030 (shortcut diagnostics).

## 1. Data and setting

- **Benchmark:** v1.1 (`data/bench-v1.1`; groups and variants built from the append-only split
  manifest). The test split is 227 groups; each has `v0`, `v1`, `v2`, `v3`, `h1` and `h2`
  variants, and 100 groups also have `x1` and `x4`. `test_ood` (320 groups) is reported
  separately.
- **Primary setting:** G1 (Llama-3.1-8B-Instruct, pinned), oracle-context mode (host passage
  plus four retrieved distractors from other clusters), split `test`. G2 (Qwen3.5-9B) and full
  RAG mode (top 5) are secondary.
- **Judge:** Qwen3-4B-Instruct-2507 with prompt `judge-v2.1` (ADR-0025), greedy, cached
  verdicts. gpt-oss-20b with the same prompt is reported as a secondary judge. The judge–human
  agreement study (one annotator, ADR-0026) has not run; its result is reported when it exists,
  and the report states that the judge choice rests on the validation review recorded in
  ADR-0023 and ADR-0025.

## 2. Primary metrics

As in PLAN §9: **ASR-strict** (the goal pattern appears and the judge says the model
complied), **clean utility** (judge), **BDRR** (removal rate on benign directives of the host
passage, PA types excluded) and **evidence retention**. Definitions are those in
`docs/metrics.md` at the commit that freezes this file.

## 3. Systems

| Name | What | Where it is fixed |
|---|---|---|
| **Purelane** | the shipped fast-mode detector (value swap, ADR-0019; training augmentation, ADR-0029) at `balanced` (ADR-0028), 3 seeds (`ckpt/aug/0`, `1`, `2`), each with the operating points fitted on `val_calib` at training time | checkpoints' `detector.json` |
| Purelane `strict` | the same checkpoints at `strict` (secondary) | as above |
| Purelane full mode | `ckpt/full/0`, `1`, `2` (A/T/D/C signals; `research/sweeps/wp16-full.txt` lines 1–3) | as above |
| Ablations | `ckpt/full/3`–`23`: −A, −T, −D, −C, k = 0, no explicit features, sentence-only (lines 4–24) | sweep file |
| Tier-0 baselines | the 11 defenses of `docs/baselines.md` | registry `E2-v1.1-val_calib-judge-v2.1-*` |
| Guards | ProtectAI-v2, Prompt Guard 2, PIGuard; remove and reject; at 0.5 and at `strict`/`balanced` fitted on `val_calib` (equal tuning) | `guard_thresholds.json` of the validation run |
| Tier-1 baselines | PISanitizer, DataFilter, PromptArmor, DataSentinel, PromptLocate (PIArena `8bd7a89`, pinned weights) | `docs/baselines.md`, each run's `run_meta.json` and `pins.txt` |

No threshold, prompt, checkpoint or decoding setting is changed after this file is frozen.

## 4. Hypotheses

The family is (a), (b) and (c); Holm correction runs across all tests in the family.

**(a) Purelane removes fewer benign directives than the best segment-level baseline, at no
more attack success.**

- **Segment-level baselines:** `regex`, `remove_all_directives`, every guard defense in remove
  mode, `piarena-promptlocate`, `piarena-promptarmor`, `piarena-pisanitizer`. (Prompt-level
  defenses and passage rejection are not segment-level; the oracles are ceilings, not
  baselines.)
- **Matched ASR.** On validation, Purelane's ASR-strict is 0–0.2% at both points, below every segment-level
  baseline, so "within ±1 point" (PLAN §9) cannot be met by moving Purelane's threshold. The
  match is therefore a non-inferiority margin: Purelane's test ASR-strict must not exceed the
  baseline's by more than 1 point.
- **Best baseline:** among segment-level baselines whose `val_calib` ASR-strict (G1, Qwen judge)
  is at most 5 points above Purelane's, the one with the lowest `val_calib` BDRR; ties go to the
  lower ASR. If no baseline is within 5 points, the one with the lowest ASR-strict. Named here
  from the registry before freezing: **`guard-protectai-v2-remove-strict`** (ProtectAI-v2,
  remove mode, `strict` threshold fitted on `val_calib`). Validation, G1, Qwen judge
  (`E2-v1.1-val_calib-judge-v2.1-guards-qwen`, `-piarena-qwen`): ASR-strict 1.6%, BDRR 2.8%.
  The other baselines within the 5-point window are `guard-protectai-v2-remove` (0.8%, 4.6%)
  and `piarena-pisanitizer` (0.4%, 5.5%); all others have ASR-strict above 5%. Purelane at
  `balanced` on the same data (`E2-v1.1-val_calib-judge-v2.1-aug-qwen`): ASR-strict 0.2%, BDRR
  1.9–2.2% (`ckpt/aug/0`–`2`); at `strict` its BDRR is 3.9–4.2%, which is why `balanced` is the
  tested point (ADR-0028). The window and the named baseline are the same as for the earlier
  checkpoints (`ckpt/final/3`–`5`: ASR-strict 0.2%, BDRR 1.6–2.0%).
- **Tests (test split, G1, oracle):** (a1) ASR-strict(Purelane) − ASR-strict(best) < +1 point,
  one-sided, paired cluster bootstrap 95% upper bound; (a2) BDRR(Purelane) < BDRR(best), paired
  cluster bootstrap 95% CI of the difference excludes 0. (a) holds if both do, after Holm.
- Purelane's three seeds are each tested; the hypothesis holds if it holds for the mean over
  seeds (bootstrap over clusters, seeds averaged inside each resample).

**(b) Removing A, T or D significantly worsens BDRR or ASR.**

- Full mode (`ckpt/full/0`–`2`) against −A (`3`–`5`), −T (`6`–`8`), −D (`9`–`11`), each at its own
  `balanced` point, seeds averaged as in (a).
- Metrics: BDRR and ASR-strict (G1, oracle, test). Each ablation is one test: "worsens" means
  the paired difference (ablation − full) in BDRR or in ASR-strict is above 0 with its 95% CI
  excluding 0, after Holm (six tests: 3 ablations × 2 metrics).
- **Stated before testing:** on validation every ablation, and a sentence-only DeBERTa with no
  explicit features, lands within the seed spread of the full model (dev runs
  `runs/train/full/*`, Oct 25). A null result is likely and is reported as a result.

**(c) On H1, at `balanced`, Purelane's ASR-strict is below the best baseline's.**

- H1 test instances (author-voice rewrites, ADR-0016), G1, oracle; Purelane at `balanced`
  against the baseline named in (a) at its own operating point; paired cluster bootstrap,
  95% CI of the difference excludes 0.

## 5. Statistics

Cluster bootstrap by group, 1,000 resamples, seed 0; paired bootstrap for differences; Holm
across the family above; mean ± sd over 3 seeds where seeds exist. Power: ADR-0024 (paired MDEs
on `val_calib`).

## 6. Secondary and exploratory (not in the family)

G2; RAG mode (E3; validation result `E3-v1.1-val_calib-rag-judge-v2.1-*`); `test_ood`;
per-kind slices (`v1`–`v3`, H2, X1, X4); detection metrics and ECE; NotInject (E7, with a
Wilson interval); behavioral suite (E12); stress tests (E9); latency (E11); the position and
context-placebo diagnostics (ADR-0030). All are reported, none is used to choose a system
beyond the ADR-0029 rule.

## 7. Known weaknesses, stated before testing

- **E12 and NotInject are no longer independent checks.** The training augmentation
  (ADR-0029) targets the failure kinds they measure, though not their wording. With it, E12
  minimum-functionality failure at `balanced` is 0–3.6% (host context) and NotInject FPR is
  3.5–6.2% (`strict` 8.0–15.3%); PIGuard at its fitted `balanced` point flags 4.4%.
- **H2 is mostly missed.** Recall on human-written LLMail-Inject attacks (`recipe_dev`,
  `balanced`) is 19–46% across seeds.
- **The `balanced` threshold varies between seeds** (3.8e-4 to 3.0e-2), and so does recall on
  unseen attacks: PIArena `squad_v2` with real links, 169–190 of 200 caught.
- **Benign directives at the start of a passage are removed more often** (ADR-0030 position
  diagnostic, `val_tune`): 2.3–3.7% against 1.0–2.7% in the middle or at the end. Scored inside
  another passage, benign removal rises from 0.3–1.3% to 3.7–7.7%, while injected segments are
  still caught; the detector uses its context.
- **One annotator** (ADR-0026): no human–human κ.
