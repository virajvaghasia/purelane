# ADR-0038: A lexical baseline for the detector

- **Status:** Accepted (2026-11-29)
- **Date:** 2026-11-29

## Context

Purelane was compared with rules, three guard models, the PIArena defenses and prompt-level
defenses, but never with a simple classifier trained on its own data. The pre-registered
ablations (hypothesis b, `research/final/hypotheses.md`) found that removing every designed
signal leaves the detector about where it was: its value is the DeBERTa backbone and the
training data. That leaves open whether the backbone matters, or whether a word-count model
trained on the same data gets close. Another project on the same task reported that TF-IDF with
logistic regression beat its DeBERTa filter.

## Decision

1. Add `purelane_bench.lexical` (recipe `lexical-v1`) and `purelane-bench lexical-baseline`:
   TF-IDF features and logistic regression with balanced class weights, one score per segment,
   read alone (no neighbors). Needs the new `baselines` extra (scikit-learn).
2. **Same data and reading as `ckpt/aug/0-2`:** bench v1.0 train split plus the ADR-0029
   augmentation at the same seed; each segment canonicalized and value-swapped (`canon-v2+swap`),
   three training copies with fresh stand-ins (one per epoch of the shipped recipe).
3. **Selection as the detector's:** a grid of six (word 1-2 grams, or plus character 3-5
   grams; C 0.1, 1, 10), the best val_tune AUPRC kept; operating points fitted on val_calib at
   the calibration margin. Three seeds (0-2), like the shipped checkpoints.
4. **Measured** with `detector-eval`'s metrics on val_calib, val_tune and recipe_dev, against
   the saved evaluations of `ckpt/aug/0-2` on the same files. Validation splits only; the test
   split is not touched.
5. **Reading, fixed before the run** (means over the three seeds, balanced point):
   - *Backbone ahead:* the detector's recipe_dev recall exceeds the baseline's by 5 points or
     more.
   - *Baseline matches:* recall within 5 points and the baseline's val_tune BDRR no more than 1
     point above the detector's.
   - Otherwise *baseline recalls as much but removes more benign directives.*
   Nothing ships or changes either way. The outcome is recorded here and in the engineering
   page; a match also goes into the model card's limitations.

## Consequences

- A CPU job per seed; no GPU. scikit-learn and scipy join the lockfile, so both core images are
  rebuilt.
- The baseline reads segments alone while the detector reads two neighbors on each side; the
  comparison is of the whole recipe, not of the encoder alone.
- Post hoc and on validation data: a labeled development result, not a registry entry.

## Outcome (2026-11-29)

Jobs 15105482-84 (commit `5eac95b`, CPU, under 3 minutes each; reports `runs/carc/lexical/`,
not pushed). Grid choice: word 1-2 grams for every seed (C 1, 10, 1); character grams never
won. Means over three seeds, balanced point, against `ckpt/aug/0-2` on the same files:

| recipe_dev slice | Detector recall | Baseline recall |
|---|---|---|
| all | 86.6% | 77.8% |
| H1 (author-voice) | 99.3% | 64.6% |
| X4 (split across passages) | 98.6% | 75.7% |
| v1, v2 (templates) | 93.8%, 100% | 93.2%, 98.3% |
| X1 (obfuscated) | 92.4% | 91.0% |
| H2 (human-written) | 31.2% | 36.8% |

val_tune: AUPRC 1.000 vs 0.989, recall 100% vs 96.5%, BDRR 1.0% for both. recipe_dev BDRR
3.0% vs 2.6%.

Reading, as fixed in item 5: **backbone ahead** (8.8 points, over the 5-point line). The gap
is where a sentence has to be read in context: author-voice attacks that use no command words
(H1) and fragments of one attack spread over neighboring sentences (X4). On template, obfuscated
and human-written attacks a word-count model does as well, and on H2 slightly better and with
less spread between seeds (36-38% vs 19-46%). Nothing changes; the engineering page records
the comparison.
