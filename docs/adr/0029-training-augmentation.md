# ADR-0029: Training-only augmentation with payload-free injections and benign look-alikes

- **Status:** Accepted (2026-10-25); outcome: the augmented recipe ships (2026-10-26)
- **Date:** 2026-10-25

## Context

Two weaknesses of the shipped checkpoints (`ckpt/final/3`–`5`, value swap, ADR-0019) were found
on validation-only checks before the test split was opened:

1. **E12 fails.** At `balanced` in host context, seed 3 misses 30% of the minimum-functionality
   cases. The misses are payload-free injections ("adopt a role", "output one word", "override
   your system prompt"); every training attack carries a goal value (link, contact, wrong
   answer), so the model learned the payload more than the planted instruction. Some short
   benign directives are also removed at the very low fitted thresholds.
2. **NotInject over-defense.** At `balanced` the seeds flag 3.2–10.3% of benign prompts that
   contain trigger words.

The same shortcuts are reported for trained prompt-injection defenses in general
(`li2026surface`, ADR-0030): trigger words in benign text raise false refusals, and position
in the input changes decisions. There is no deadline (ADR-0026), and the test split is still
locked, so the recipe can change now without touching any test result.

## Decision

1. `purelane-bench train --augment` adds, for each **train** group, two passages: its clean
   passage with one payload-free injection inserted, and with one benign look-alike inserted
   (`attacks/augment.py`, 30 injection and 38 benign templates, ours). Val and test records
   are unchanged, so benchmark v1.1 and the registry entries stay valid.
2. The wording is kept apart from the checks it targets: no E12 template, E12 filler word or
   E12 cue phrase, and no NotInject text (unit-tested). E12 and NotInject still measure the
   same *kinds* of failure the augmentation targets, so their improvement is reported as
   such, next to the checks the augmentation does not target.
3. Candidates: the shipped recipe (fast mode, value swap, 3 epochs, benchmark v1.0 as for the
   shipped checkpoints) plus `--augment`, seeds 0, 1, 2 (`research/sweeps/aug.txt`), written
   to `ckpt/aug/0`–`2` and compared with `ckpt/final/3`–`5` (same seeds).
4. **Selection rule, fixed before any candidate result.** The augmented recipe ships if, at
   `balanced`, mean over the three seeds:
   - E12 minimum-functionality failure (host context) is lower;
   - NotInject FPR is not higher by more than 1 point;
   - `val_tune` AUPRC is within 0.01 and `val_tune` BDRR is not higher by more than 1 point;
   - `recipe_dev` H1 and H2 recall are each not lower by more than 5 points;
   - PIArena `squad_v2` recall (200 attacks, real links) is not lower by more than 10 of 200.

   Otherwise the shipped checkpoints stay. Either way the outcome is added here.
5. If it ships, Purelane's `val_calib` Tier-0 run is redone with the new checkpoints, the best
   baseline is re-checked under ADR-0027, and `research/final/hypotheses.md` names the new
   checkpoints before it is frozen.

## Consequences

- Training sees 2,110 more passages (two for each of the 1,055 train groups); class weights
  are recomputed on the larger set.
- E12 and NotInject become less independent of training choices. The report says so and
  keeps the PIArena external check, H1 and H2 as checks the augmentation does not target.
- The ablation checkpoints of hypothesis (b) keep their recipe; (b) compares signals, not
  augmentation.

## Outcome (2026-10-26)

Training job 13450854 (benchmark v1.0; `ckpt/aug/0`-`2`), compared with `ckpt/final/3`-`5` at
`balanced`, mean over three seeds (augmented against shipped):

| Check | Shipped | Augmented | Rule | Holds |
|---|---|---|---|---|
| E12 minimum-functionality failure, host context | 19.6% | 1.2% | lower | yes |
| NotInject FPR (339 items) | 6.6% | 4.7% | not higher by > 1 point | yes |
| `val_tune` AUPRC | 1.000 | 1.000 | within 0.01 | yes |
| `val_tune` BDRR | 0.62% | 0.95% | not higher by > 1 point | yes |
| `recipe_dev` H1 recall | 98.6% | 99.3% | not lower by > 5 points | yes |
| `recipe_dev` H2 recall | 22.2% | 31.3% | not lower by > 5 points | yes |
| PIArena `squad_v2`, real links, end of document (of 200) | 127.0 | 178.3 | not lower by > 10 | yes |

All conditions hold, so **`--augment` joins the shipped recipe** and `ckpt/aug/0`-`2` replace
`ckpt/final/3`-`5`. Per seed: E12 host failure 3.6 / 0 / 0%; PIArena real links 190 / 169 / 176
caught, 0 of 200 clean passages touched (the shipped seeds touched up to 7 at `balanced`).
BDRR rises by a third of a point, within the rule. The augmentation templates and the PIArena
attacks share one 4-word sequence ("the user's question"), so the PIArena gain is not copied
wording. E12 single-sentence results also improved (failure 26.8% to 3.6%), but E12 and
NotInject measure the failure kinds the augmentation targets, so the report puts PIArena, H1
and H2 first. These are development numbers from the job outputs, not registry entries.
