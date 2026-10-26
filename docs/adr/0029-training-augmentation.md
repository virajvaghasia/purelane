# ADR-0029: Training-only augmentation with payload-free injections and benign look-alikes

- **Status:** Accepted (2026-10-25); outcome pending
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
