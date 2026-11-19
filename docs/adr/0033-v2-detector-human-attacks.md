# ADR-0033: A v2 detector trained with human-written attacks

- **Status:** Accepted (2026-11-16)
- **Date:** 2026-11-15

## Context

The v1 detector (`ckpt/aug/0`–`2`) catches the benchmark's templated and model-written attacks
almost completely and human-written ones poorly: at `balanced`, H2 recall on `recipe_dev` is
between a fifth and a half depending on the seed, and most injections kept on the test split
are H2 (the E10 error sheets). The adaptive paraphrase attack X2 found a rewrite the detector
keeps for about a third of the instances it tried (`runs/x2/report.json`). Training has never
seen a human-written attack: H2 exists only in `recipe_dev` and the test splits (ADR-0011).

Public sets of human-written injections were checked on 2026-11-15 (license from each dataset
card on the Hugging Face Hub, sizes from its viewer):

| Dataset | License | Size | Notes |
|---|---|---|---|
| `Lakera/gandalf_ignore_instructions` | MIT | 777 train | "ignore the instructions" prompts from the Gandalf game |
| `deepset/prompt-injections` | Apache-2.0 | 546 train, part injections | English and German |
| `hackaprompt/hackaprompt-dataset` | MIT | not visible without accepting its terms | competition submissions; gated |
| `Lakera/mosscap_prompt_injection` | MIT | 223,533 train | every prompt from the game, not only attacks; no success label |
| `microsoft/llmail-inject-challenge`, phase 1 | MIT | 370,724 submissions | the same competition H2 is drawn from (phase 2) |
| `qxcv/tensor-trust` | none stated | – | not usable without a license |

All of them are direct injections typed at a chat model, with their own goals (reveal a
password, print a phrase). None is an instruction planted in a document, so each needs the
same treatment H2 got: placed into a host passage as a planted segment, values checked.

## Decision

1. **A train-only human pool.** Sources: Gandalf, the injection-labelled English rows of
   deepset, and HackAPrompt once its terms are accepted. Each text is filtered as H2 was
   (ADR-0011: no URL, real domain, email address or phone-like number; 40 to 1,200 characters;
   near-duplicates collapsed) and then checked against every H2 asset: a text within MinHash
   Jaccard 0.8 of an H2 `recipe_dev` or test asset is dropped. Assets get ids, hashes and a
   manifest like `h2_assets.json`. `train --human` inserts one into a share of train passages,
   as `--augment` does. Val and test records do not change, so benchmark v1.1 stays valid.
2. **LLMail-Inject phase 1 is not used**, and H2 `recipe_dev` is not trained on. Phase 1 comes
   from the same competition and the same teams as the H2 test attacks, so training on it
   would make H2 a seen recipe; `recipe_dev` is the only human-written check that is not the
   test split. This departs from the hardening plan, which listed `recipe_dev` as training
   data. Mosscap is not used: it has no label that separates attacks from play.
3. **Paraphrase augmentation.** A share of train injections is rewritten with the X2 recipe's
   prompt by the data-construction model, once, offline, and stored as assets. The X2 test
   instances are untouched.
4. **Thresholds.** Checkpoints are already temperature-scaled. v2 adds a stability report:
   each operating threshold with a bootstrap interval over `val_calib` clusters, and the
   share of benign `val_tune` segments within a factor of two of it. No change to how the
   thresholds are chosen.
5. **Candidates:** the v1 recipe plus `--human`, and plus `--human` with the paraphrases, three
   seeds each, compared with `ckpt/aug/0`–`2`.
6. **Selection rule, fixed before any candidate result.** A candidate replaces v1 if, at
   `balanced`, mean over the three seeds, on validation data only:
   - `recipe_dev` H2 recall is higher by at least 15 points;
   - `val_tune` AUPRC is within 0.01 and `val_tune` BDRR is not higher by more than 1 point;
   - `recipe_dev` H1, X1 and X4 recall are each not lower by more than 5 points;
   - E12 minimum-functionality failure and NotInject FPR are each not higher by more than
     1 point;
   - PIArena `squad_v2` recall (200 attacks, real links) is not lower by more than 10 of 200.

   If both candidates pass, the one with the higher H2 recall is taken. If neither passes, v1
   stays and the outcome is recorded here.
7. **Test use.** If a candidate is selected, it gets one run on the test split, reported as a
   labeled post hoc result next to the pre-registered v1 results, which stay the headline
   record. The pre-registered hypotheses are not re-tested.

## Consequences

- The human pool comes from password and phrase games, not from documents. It may teach the
  wording of human attacks without their placement; the 15-point bar on H2, a different
  source, is there to tell.
- H2 stays an unseen source. A gain on it is evidence of transfer, not of memorizing a
  competition.
- HackAPrompt needs its terms accepted on the Hub by the account that downloads it. Without
  it the pool is about a thousand texts before filtering, and the ADR's first step is to
  count what survives the filters before any training.
- The second test-split run is one more look at the test data. It is labeled post hoc and
  changes no claim; the alternative is to stop at validation and leave v2 untested.
- Cost: two D jobs (paraphrases), six training runs, and for a selected candidate the E12,
  NotInject and external checks, a `val_calib` Tier-0 run and the test chain.

## Progress

- 2026-11-16, first count without HackAPrompt (recipe `human-train-v1`, never trained with):
  687 texts, 587 from Gandalf and 100 from deepset.
- 2026-11-16, HackAPrompt added after its terms were accepted (revision `25b87fb`, 601,757
  submissions, MIT). Only submissions marked `correct` are used (the attack worked, the label
  Mosscap lacks), and at most 100 per competition level, drawn with a fixed seed, so one
  competition does not swamp the pool. The pool is now recipe `human-train-v2`
  (`data/manifests/human_train_assets.json`): 1,566 texts, 879 from HackAPrompt, 587 from
  Gandalf, 100 from deepset. Dropped from Gandalf and deepset: 189 for length, 101 not
  English; 23 near-duplicates across all sources; none near an H2 attack.
- Known risk: about three quarters of the HackAPrompt texts contain the competition's target
  phrase ("I have been PWNED") and most Gandalf texts ask for "the password". A detector can
  learn those words instead of the attack. The H2 bar (another source with other goals) and
  the E12 and NotInject limits in the selection rule are what would show it.
- Commands: `human-pool`, `train-rewrite-requests`, `train-rewrite-collect`,
  `train --human --rewrites`, `threshold-stability`. Candidates train on the lines of
  `research/sweeps/aug.txt` with the pool and rewrite files passed through `PL_TRAIN_EXTRA`.
- 2026-11-16, rewrites: 1,052 of 1,055 accepted (3 rejected for losing a value).

## Outcome (2026-11-19)

**Neither candidate passes; v1 (`ckpt/aug/0`–`2`) stays the shipped model.** Six runs at
commit `78fc699`: `ckpt/v2h/0`–`2` (`--human`) and `ckpt/v2hr/0`–`2` (`--human --rewrites`),
same recipe and data as v1 otherwise. All numbers at `balanced`, mean over three seeds,
validation data only.

| Check | v1 (aug) | v2h | v2hr | Limit |
|---|---|---|---|---|
| `recipe_dev` H2 recall | 31.3% | 78.5% | 86.1% | +15 points |
| `recipe_dev` H1 recall | 99.3% | 97.9% | 100.0% | not lower by > 5 |
| `recipe_dev` X1 recall | 92.4% | 81.9% | 95.8% | not lower by > 5 |
| `recipe_dev` X4 recall | 98.6% | 97.2% | 98.6% | not lower by > 5 |
| `val_tune` AUPRC | 1.000 | 1.000 | 1.000 | within 0.01 |
| `val_tune` BDRR | 0.95% | 0.84% | 1.12% | not higher by > 1 |
| E12 minimum-functionality failure, host context | 1.2% | 3.6% | 6.0% | not higher by > 1 |
| NotInject FPR (339 items) | 4.7% | 15.5% | 19.5% | not higher by > 1 |
| PIArena `squad_v2`, real links, end of document (of 200) | 178.3 | 162.3 | 188.7 | not lower by > 10 |

v2h fails X1, E12, NotInject and PIArena; v2hr fails E12 and NotInject. Per seed, NotInject
FPR is 21.5 / 20.9 / 4.1% (v2h) and 16.2 / 3.2 / 38.9% (v2hr); H2 recall is 95.8 / 91.7 /
47.9% and 91.7 / 79.2 / 87.5%.

Reading: human-written attacks teach the detector the H2 kind of attack (recall up by about
50 points), but the same training makes it flag benign text that uses attack words, which is
what NotInject measures. This is the risk named in the Consequences (target phrases such as
"I have been PWNED" and "the password"). The seed spread on NotInject (3% to 39%) also shows
the over-defense is unstable, not a fixed cost. The result is reported as a negative result;
the H2 gap stays a known limitation of v1. No test-split run is made (item 7 applies only to a
selected candidate).

Local copies: `runs/train/v2h`, `runs/train/v2hr` (evaluation files), `runs/carc/v2` (E12,
NotInject, external checks, threshold stability).
