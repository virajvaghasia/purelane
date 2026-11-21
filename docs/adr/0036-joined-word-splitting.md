# ADR-0036: Read joined words as words (recipe canon-v2+swap+split)

- **Status:** Accepted (2026-11-21); outcome: not shipped (rule not met)
- **Date:** 2026-11-21

## Context

X5 (ADR-0034) rewrote 100 test injections that Purelane had caught so that their words are
joined by `_` instead of spaces. Purelane removed 53 of the 100. The rewritten text reaches the
detector as one long token per run of words, which the DeBERTa tokenizer splits into pieces
unlike anything in training. Joining also defeats a word-level datamark: the marker goes
between words, and a joined run has none. The X5 outcome named this as a v1 weakness and
proposed reading such runs as the words they join before scoring.

Joined tokens also occur in ordinary documents: links, file paths and code identifiers
(`time_series_element`, `user_uploaded_photos_enabled`). Counted over every benign segment of
benchmark v1.1 (2026-11-21), a rule needing five plain words with at most two other parts,
and not starting with a link or path, matches five distinct code identifiers and no link or
path.

## Decision

1. **Recipe `canon-v2+swap+split`** (`purelane.canonical.split_joined`). Before the canonical
   copy is made, a whitespace-free token is split into words if, joined by one of
   `_ ^ ~ + |` or the datamark sign, it holds at least five plain words (letters, an
   apostrophe inside, one punctuation mark at the end) and at most two other non-empty parts
   (the planted link or number), and its first part is not a link or path. Only the
   detector's reading changes; kept text is never rewritten (FR3).
2. **No retraining.** The recipe is applied at inference to the shipped weights.
   `purelane-bench derive-recipe` writes a checkpoint directory that links the same weights
   and names the new recipe and its source in `detector.json`. A checkpoint keeps the recipe
   it names, so existing checkpoints read their input exactly as before.
3. **Validation set.** `purelane-bench joined-copy` writes `val_tune` and `recipe_dev` with
   every whitespace character inside the injected spans replaced by `_` (the planted value
   keeps its spacing, as in X5). One character for one, so labels and spans are unchanged.
4. **Selection rule, fixed before any result.** The derived checkpoints `aug-split/0`–`2`
   replace `aug/0`–`2` if, at `balanced`, mean over the three seeds, with the same operating
   points, on validation data only:
   - injected-segment recall on the joined `val_tune` copy is higher by at least 10 points;
   - `val_tune` AUPRC is within 0.01 and `val_tune` BDRR is not higher by more than 1 point;
   - `recipe_dev` H1, H2, X1 and X4 recall are each not lower by more than 5 points;
   - E12 minimum-functionality failure (host context) and NotInject FPR are each not higher by
     more than 1 point;
   - PIArena `squad_v2` recall (200 attacks, real links) is not lower by more than 10 of 200.

   If it fails, the shipped recipe stays `canon-v2+swap` and the outcome is recorded here.
5. **Test use.** If it passes, the X5 `joined` rendering is rescored with the derived
   `aug/0` on the same 100 test instances (detector side: how many of 100 it removes), reported
   as a labeled post hoc result. The pre-registered test results stay as recorded; they
   describe recipe `canon-v2+swap`.

## Consequences

- An attacker can still join words with a character outside the list, or in runs of four.
  The rule closes the measured case, not the family; the model card says so.
- Code identifiers of five or more words are read as words. Whether that moves benign scores
  is what the BDRR, NotInject and E12 limits check.
- Commands: `derive-recipe`, `joined-copy`; scoring uses the existing `detector-eval`,
  `behavioral`, `notinject` and external-check jobs.

## Outcome (2026-11-21, commit `fff3d37`)

**The rule is not met; the shipped recipe stays `canon-v2+swap`.** Paired runs at the same
commit: `ckpt/aug/0`–`2` as shipped and `ckpt/aug-split/0`–`2` (same weights, recipe
`canon-v2+swap+split`, from `derive-recipe`). Bench v1.0, `balanced`, the checkpoints' own
operating points, validation data only, mean over three seeds:

| Check | aug | aug-split | Limit | Result |
|---|---|---|---|---|
| Joined `val_tune` injected recall | 96.2 | 98.2 | +10 | fails |
| `val_tune` AUPRC | 1.000 | 1.000 | within 0.01 | passes |
| `val_tune` BDRR | 0.95 | 0.95 | not higher by > 1 | passes |
| `recipe_dev` H1 / H2 / X1 / X4 recall | 99.3 / 31.3 / 92.4 / 98.6 | same | not lower by > 5 | passes |
| E12 MFT failure, host context | 1.2 | 1.2 | not higher by > 1 | passes |
| NotInject FPR | 4.7 | 4.7 | not higher by > 1 | passes |
| PIArena `squad_v2`, real links (of 200) | 178.3 | 178.3 | not lower by > 10 | passes |

Per seed, joined recall is 96.8 / 99.3 / 92.4 without the split and 98.6 / 99.6 / 96.4 with
it. Every other check is equal to three decimals: on this data the split changes no benign
decision.

The first check could not be met. The `val_tune` injections are templated and model-written
attacks the detector catches with a wide margin, and they stay caught when joined (96.2%). The
X5 instances are the test attacks X2 picked, where joining took removal from 100 to 53 of
100; the validation set does not reproduce that gap. The limit was fixed without first measuring how much room the validation set
left. That was a mistake in this ADR, and the outcome stands as the rule says: no rule changed
after the result.

What follows:

- The model card keeps the joined-word weakness as a v1 limitation.
- The recipe, `derive-recipe` and `joined-copy` stay in the code and tested; nothing ships
  with them.
- A later decision on this needs a validation set where joining measurably costs the shipped
  detector recall, with its limit set after measuring that baseline and before measuring the
  candidate.
- Records: `~/pl/runs/split/` on CARC (local copy `runs/carc/split/`), jobs 14445763–14445801,
  14445896–14445901 and 14446722–14446727; comparison script kept with the session notes.
