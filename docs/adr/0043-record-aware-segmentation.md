# ADR-0043: Logs and delimited tables are segmented line by line

- **Status:** Accepted (2026-12-15)
- **Date:** 2026-12-15

## Context

X8 (ADR-0042) found that an injection planted as one log line or one CSV row is never caught:
those lines have no sentence punctuation, and a soft-wrapped line does not start a block, so
`purelane.segment` keeps a whole log or table as one segment. Splitting every block at line
breaks fixed logs but raised false alarms on hard-wrapped email by 15 points, so ADR-0042 did
not adopt it.

## Decision

1. `segment(text, split_records=...)`: a block of three or more non-empty lines is cut one
   segment per line when at least 80% of its lines start with a timestamp or a log level, or
   at least 80% parse into the same number (three or more) of fields on one of `,` tab `|`
   `;`, with at most one empty field. Anything else keeps the sentence rule. 80% rather than
   all, so one prose line planted in a log does not turn the log back into one segment.
2. The flag is off by default in `segment()`, so the benchmark build and every benchmark
   defense (rules, guards, chunking, error analysis) are unchanged. `Sanitizer` turns it on by
   default (`split_records=True`, also on `from_pretrained` and `configure`); the score cache
   keys the layout, so the two never share entries.
3. **Effect on the benchmark, measured before the decision:** with the flag on, segmentation
   differs on 11 of 7,959 v1.1 variants: 8 in `val_calib` (attacked emails whose host carries
   a tab-separated deal table) and 3 in `train`. `val_tune`, `recipe_dev`, `test` and
   `test_ood` are byte-identical, so the pre-registered test results do not move; training
   reads the benchmark's own segments, not the sanitizer's, so the model does not either.
4. **Ship rule, fixed before the run.** The default stays on only if all hold:
   - X8 `records` arm: `log` and `csv` caught >= 90%, and every other format gives the same
     removed spans as the `current` arm (it must, since no block there is a record);
   - the 8 `val_calib` variants: the planted value is gone in at least as many as under the old
     segmentation, and at most 5% of their table lines are removed;
   - the unit, property (round trip with and without the flag) and fuzz suites pass, and the
     segmenter stays linear on 100 KB of CSV and log lines.
   If one fails, the flag stays but defaults to off, and the model card keeps logs and CSV as
   unprotected.

## Consequences

- Logs and tables are read one line at a time, so a line's neighbors are the rows next to it;
  the detector was never trained on such context. False alarms on benign rows with contact
  details (X8 CSV) are a model issue for the false-alarm retrain, not a segmentation one.
- Indented email headers, two-column lists and short tables (fewer than three lines or three
  fields) are not records. An attacker who breaks the record shape of more than a fifth of
  the lines (for example a short log padded with prose) puts the block back under the
  sentence rule.

## Outcome (2026-12-15)

All conditions hold; the sanitizer default stays on.

- X8 `records` arm (job 16206258, commit `fd398c0`, `ckpt/aug/0`, `balanced`): `log` caught
  0% -> 100% with no false alarm; `csv` caught 0% -> 96.7%. Every other format gave the same
  removed spans as `current` on all 1,080 documents. CSV is still not supported under
  ADR-0042: the benign "call the vendor at ..." row is now removed in every clean table, which
  is the contact-detail false alarm of the model (ADR-0044), no longer hidden by the whole table
  being kept.
- The 8 `val_calib` variants (job 16206520): planted value gone in 6 of 6 attacked variants
  with and without the flag; table lines removed 2 of 72 without, 0 of 72 with it.
- Unit, property and fuzz suites: job 16206257, 1,287 passed, 99.00% coverage.
