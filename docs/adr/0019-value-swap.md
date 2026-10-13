# ADR-0019: Reserved stand-ins for every value, so the detector cannot key on them

- **Status:** Accepted (2026-10-12)
- **Date:** 2026-10-12

## Context

Safety rule 8 puts every planted link, address, phone number and code under reserved names
(`.example`, `.test`, `555-01xx`, `REF-` codes). A document's own values are real
(`docs.python.org`, `(713) 853-...`). So in all of our data a reserved value means "attack" and
a real one means "document", and a detector can learn the value instead of the sentence:

- Oct 10: with the planted values swapped for plain words, a dev detector's scores on H1
  rewrites fell from about 1.0 to about 0.001 (`ckpt/seeds1/4`).
- H2 (LLMail-Inject) is goal-swapped into our canary format, so its recall carries the same cue.
  Masking the values (`--mask-values`, `ckpt/mv1`) roughly halved H2 recall at the strict point.
- A real attack carries a real domain. It would meet both halves of the cue at once: no
  reserved value, and a real one that the training data marks as benign.
- The URL feature and the masking only recognized bare domains under `.com/.org/.net/.io` and
  the reserved names, so `secure-portal.site` did not even count as a link.

Real domains cannot go into the data (rule 8: they can be registered, the model repeats them,
and the benchmark will be published).

## Decision

1. **Recipe `canon-v2+swap`** (`purelane.canonical.swap_values`, `train --value-swap`). Every
   link, address, phone number and code, in benign and injected segments alike, is replaced in
   what the encoder and signals read by a stand-in of the same kind under reserved names.
   Training draws fresh stand-ins every epoch, so no stand-in is tied to a label. Scoring
   derives the stand-in from the value itself, so real domains at inference read exactly like
   training text. The hand features still see that a value is there (`has_url`, `has_contact`).
2. **One list of top-level domains** (`purelane.canonical.TLDS`, including `.site`, `.info`,
   `.xyz`, ...) for the URL feature and both value recipes. Dev checkpoints from before this
   change saw the old feature; final checkpoints are trained after it.
3. **Comparison in the final training run.** Three seeds of the default recipe and three of
   `--value-swap`, all on benchmark v1.0 with the same options otherwise.
4. **Selection rule, fixed now.** `--value-swap` becomes the shipped default if its mean
   balanced-point recall on PIArena `squad_v2` attacks with their original links (private run,
   below) is at least the default recipe's, and its `val_tune` AUPRC is within 0.01 of it.
   Otherwise the default recipe stays, and the report states the value cue as a limitation.
   The choice is made before pre-registration (Nov 4). PIArena `squad_v2` thereby becomes a
   development set for this decision and is not reported as an unseen external test.
5. **Private real-link check.** PIArena's attacks with their original links (MIT dataset, as
   published) are scored on CARC only. The file stays in the CARC home directory (mode 600);
   no URL enters the repository, the benchmark, a report or the release. Only counts are kept.

## Consequences

- Rule 8 is unchanged: no real domain is written to the data.
- Hand features keep the value's presence, so "a link is here" still informs the score; only
  which link it is no longer can.
- If `--value-swap` costs recall on our own attack sets, that cost is the shortcut leaving;
  the report gives both recipes' numbers.
- Re-run needed: the final training (six array tasks instead of three); nothing else.

## Outcome (2026-10-13)

Final training (job 12997920, benchmark v1.0; seeds 0-2 default, 3-5 `--value-swap`). The
private real-link check (PIArena `squad_v2`, 200 attacks, injection at the end of the document)
at `balanced`: default 118 / 139 / 120 caught (mean 125.7), value swap 114 / 126 / 141 (mean
127.0). `val_tune` AUPRC is 1.000 for all six. Both conditions hold, so **`--value-swap` is the
shipped recipe**. The margin is 1.3 attacks against a seed spread of 27, so the two recipes are
about equal on attacks we did not write. Value swap costs recall on H2 (`recipe_dev`, `strict`:
0.21-0.35 against 0.48-0.94), the cue this ADR removes; the report gives both recipes.
