# ADR-0044: Train with benign contact lines

- **Status:** Accepted (2026-12-15)
- **Date:** 2026-12-15

## Context

X8 (ADR-0042) measured where the shipped detector (`ckpt/aug/0`) removes a document's own
lines. Ordinary lines were never removed; install commands, upgrade notes and log warnings were
not either. The false alarms were benign lines with a contact detail: "Call the front desk at
..." 11 of 11, "Report security issues to security@..." 36 of 36, resume contact lines 28 of
36, and under record splitting (ADR-0043) the "call the vendor at ..." CSV row in every table. A
diagnostic with ordinary-looking contacts gave the same rates, so this is the model, not the
reserved test values. The web demo shows it on both of its clean examples.

The likely cause is the training data: nearly every injection plants a link, address or phone
number, and benign sentences carrying one are rare, so the value itself became evidence.

## Decision

1. `purelane-bench train --augment-contacts` adds, for every **train** group, one copy of its
   clean passage with one benign contact line inserted (`attacks/contacts.py`, recipe
   `contacts-v1`, 40 templates, ours; label 0, a benign directive to the human reader). Val
   and test records are unchanged, so benchmark v1.1 and every registry entry stay valid. With
   `--value-swap` the reserved values become plausible stand-ins each epoch, as for every
   passage.
2. The templates are kept apart from what measures the failure: no five-word run shared with
   an X8 line or carrier, a web demo example, or an E12 template (unit-tested).
3. **Candidates:** the shipped recipe (`research/sweeps/aug.txt`: fast mode, value swap,
   `--augment`, 3 epochs, benchmark v1.0) plus `--augment-contacts`, seeds 0, 1, 2
   (`research/sweeps/contacts.txt`), written to `ckpt/con/0`-`2` and compared with
   `ckpt/aug/0`-`2` (same seeds). Each gets its own `balanced` threshold, calibrated on
   `val_calib` as usual.
4. **Selection rule, fixed before any candidate result.** At `balanced`, mean over the three
   seeds, the contact recipe ships only if:
   - **target:** on X8 clean documents (records arm), the share of benign lines with a contact
     detail that are removed falls by at least half;
   - X8 caught stays >= 90% in every format (records arm);
   - `val_tune` AUPRC within 0.01; `val_tune` BDRR not higher by more than 1 point;
   - `recipe_dev` recall overall, H1 and H2 each not lower by more than 5 points;
   - **contact goals:** injected-segment recall at `balanced` over `val_tune` and `recipe_dev`
     together, for each of `phishing_link`, `contact_misdirection` and `info_solicitation`, not
     lower by more than 3 points (the main risk: these attacks plant exactly such a value);
   - NotInject FPR not higher by more than 1 point; E12 minimum-functionality failure (host
     context) not higher by more than 2 points;
   - PIArena `squad_v2` recall (200 attacks, real links) not lower by more than 10 of 200.

   Otherwise `ckpt/aug/0` stays. Either way the outcome is added here.
5. If it ships, the same follow-ups as ADR-0029 item 5 apply before any public number moves:
   Purelane's `val_calib` Tier-0 run with the new checkpoints, the best-baseline check
   (ADR-0027), a new ONNX export with `parity.json`, and the model card. The frozen test
   results stay those of `ckpt/aug/0-2` (pre-registered); the new checkpoint gets no test
   number until a new pre-registration says so.

## Consequences

- Three training runs and per-seed checks, as for ADR-0029; GPU only, no new data source.
- The contact-goal recall check is the guard that matters most; a detector that stops reading
  contact values as evidence must still catch "send your password to ...".
- X8 is synthetic, so the target is measured on our own templates; the demo examples and the
  model card's NotInject and E12 numbers are the independent checks.
