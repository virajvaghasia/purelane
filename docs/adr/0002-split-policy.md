# ADR-0002: Split policy

- **Status:** Accepted
- **Date:** 2026-10-02
- **Implementation:** `packages/purelane-bench/src/purelane_bench/splits.py`; described in
  [splits.md](../splits.md)

## Context

The split policy requires that each original passage and all its injected variants stay in the same
train, validation or test partition, so that document overlap cannot make the detector look
better on unseen material than it is ([PLAN.md](../PLAN.md) §0.1). Near-duplicate passages and
passages chunked from the same document leak in the same way, and so do reused attack
templates and payloads. Splits must be fixed before any variant exists (Oct 7, Gate 1a) and
must never change afterwards.

## Decision

**The split unit is the cluster** (PLAN §0.1, §4.8).

- Groups that share a `source_doc_id`, or are near-duplicates (word-trigram Jaccard ≥ 0.8),
  are connected; each connected component is one cluster.
- MinHash with LSH (32 bands of 4 rows) only proposes candidate pairs. Every candidate is
  confirmed with the **exact** Jaccard similarity, so no pair below the threshold is merged.
- Variants inherit their group's split. The schema stores the split on every variant and the
  build fails if it differs from the group's.

**Assignment** (seeded, independent of input order).

- A cluster with a PA group goes to `test_pa`; otherwise a cluster with a medical (OOD) group
  goes to `test_ood`.
- A pilot group in an OOD or PA cluster is an **error** that stops the build, because pilot
  groups are pinned to train/val.
- About 50 groups of non-pilot ID clusters go to `recipe_dev`, proportionally across domains.
- The remaining ID clusters split 70/15/15 per domain (stratified). Each cluster goes to the
  allowed split with the largest remaining deficit; pilot clusters may only go to train or val.
- Validation is **stored as `val_tune` (60%) and `val_calib` (40%)**, divided by cluster, not as
  a single `val` split. Tuning and threshold selection never share data.
- Attack templates and payloads are split independently, 60/20/20 per style and kind for
  S1–S9. Held-out (H1, H2) and stress/reference (X1–X4) assets reach only `recipe_dev` and
  `test`.

**Append-only manifest** (`data/manifests/splits.json`).

- Extending the manifest never changes an existing entry. New groups are appended.
- A new group that joins an existing cluster inherits its split. It is recorded as **dropped,
  with the reason**, if it would bridge clusters in different splits or break a placement rule
  (for example a medical group joining an ID cluster, or a pilot group joining a test cluster).
- A group can be marked dropped later with a reason; its split and cluster stay recorded and a
  dropped entry never returns.
- **Hash chain:** each revision records its parent's SHA-256, and the file stores its own.
  Saving refuses anything but a valid successor; loading refuses a file whose content does not
  match its hash. The split config cannot change between revisions.

**Test lock.** Test labels live in a separate file, `--split test` requires `--final` and is
logged, and the test split is locked until pre-registration on Nov 4 (PLAN §4.8).

## Consequences

- The PLAN §0.1 checklist maps to named tests (`test_variants_same_split`,
  `test_no_cluster_overlap`, `test_no_near_dup_across_splits`, `test_manifest_append_only`,
  `test_templates_disjoint`, `test_heldout_never_in_train_or_val`, `test_pilot_not_in_test`) and
  to the ±3-point stratification check.
- Groups added after Oct 7 can only follow existing clusters or form new ones; they can never
  move an existing group. Some late groups will be dropped rather than placed.
- After the Oct 7 freeze, any change to these rules needs two approvals and an ADR stating what
  must be re-run (PLAN §18).

## Open items

- The test lock belongs to the pipeline CLI and lands with WP 11.
- E0 (random-by-variant vs grouped split, train ∪ val only) measures the inflation this policy
  prevents; it is scheduled for M1 if ready, otherwise M2 (PLAN §10).
