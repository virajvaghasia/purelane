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
