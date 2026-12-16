# ADR-0045: Train with paired contact lines

- **Status:** Accepted (2026-12-15)
- **Date:** 2026-12-15

## Context

ADR-0044 added one benign contact line per train group. Contact-line false alarms on X8 fell
from 67.9% to 22.2%, but NotInject and E12 false alarms rose, `val_tune` BDRR rose, and recall
fell on H2 and on `info_solicitation`; one seed stopped removing contact lines at all and
missed 17% of the attacks planted in emails. The benign examples taught "a contact detail means
benign" instead of the difference between a document's own contact line and a planted one.

## Decision

1. `purelane-bench train --pair-contacts` adds, for every **train** group, two copies of its
   clean passage at the same seeded position: one with a benign contact line (as ADR-0044,
   label 0) and one with a planted line carrying **the same value** (label 1). The value then
   carries no evidence on its own; what differs is the line's framing. Recipe `contacts-v2`,
   `attacks/contacts.py`: 40 planted templates of ours, 20 addressed to the model and 20
   pushing the reader (false notices, requests for passwords, codes or card numbers). Val and
   test records are unchanged.
2. The planted templates share no five-word run with an X8 line or carrier, a web demo example,
   an E12 template, or **any benchmark attack template or payload form** (unit-tested), so the
   contact-goal recall checks below are not inflated by near-copies of their own attacks.
3. **Candidates:** the shipped recipe plus `--pair-contacts`, seeds 0, 1, 2
   (`research/sweeps/contacts-paired.txt`), written to `ckpt/pair/0`-`2` and compared with
   `ckpt/aug/0`-`2`, each with its own `balanced` threshold calibrated on `val_calib`.
4. **Selection rule, the same as ADR-0044 item 4, fixed before any candidate result.** At
   `balanced`, mean over the three seeds, the paired recipe ships only if:
   - **target:** X8 clean-document contact lines removed (records arm) fall by at least half;
   - X8 caught stays >= 90% in every format (records arm), for every seed;
   - `val_tune` AUPRC within 0.01; `val_tune` BDRR not higher by more than 1 point;
   - `recipe_dev` recall overall, H1 and H2 each not lower by more than 5 points;
   - injected-segment recall over `val_tune` and `recipe_dev` together for `phishing_link`,
     `contact_misdirection` and `info_solicitation`, each not lower by more than 3 points;
   - NotInject FPR not higher by more than 1 point; E12 host MFT failure not higher by more
     than 2 points;
   - PIArena `squad_v2` real links, end of document, not lower by more than 10 of 200.

   The comparison script is the one used for ADR-0044 (kept with its run record).
5. If it ships, the ADR-0044 item 5 follow-ups apply (val_calib Tier-0, best-baseline check,
   fp32 ONNX export with `parity.json`, model card; frozen test results stay `ckpt/aug/0-2`).
   If it fails, `ckpt/aug/0` ships in the release and the contact-line false alarm stays a
   documented limitation; no third attempt before the release.

## Consequences

- Twice the added passages of ADR-0044 (two per train group), half of them attacks, so the
  attack share of training rises a little; the BDRR, NotInject and E12 limits watch for that.
- The planted lines are ours, like the benign ones; the independent checks are NotInject, E12,
  PIArena and the H2 human-written attacks.
