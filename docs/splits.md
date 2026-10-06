# Splits and the split manifest

`purelane_bench/splits.py` implements PLAN §4.8 and the reviewer requirement in PLAN §0.1: **an
original passage and every variant made from it stay in one split.** The split rules freeze on
**Wed Oct 7** (Gate 1a).

## Splits

| Split | What goes there |
|---|---|
| `train` | 70% of in-domain (ID) groups |
| `val_tune`, `val_calib` | 15% of ID groups, divided 60/40 by cluster: tuning vs calibration and thresholds |
| `test` | 15% of ID groups; locked until pre-registration (Nov 4) |
| `test_ood` | every cluster with an out-of-domain (medical) group |
| `test_pa` | every cluster with a provenance-ambiguous (PA) group |
| `recipe_dev` | about 50 ID groups, used only to build the H1/H2/X recipes |

## How groups are assigned

1. **Clusters.** Groups are connected when they share a `source_doc_id` or are near-duplicates
   (word-trigram Jaccard ≥ 0.8). MinHash with LSH (32 bands of 4 rows) proposes candidate pairs
   and exact Jaccard confirms each one, so no pair below the threshold is merged and a pair at
   0.8 is missed with probability below 10⁻⁷. Each connected component is one cluster, and the
   split unit is the cluster.
2. **Fixed splits.** A cluster with a PA group goes to `test_pa`; otherwise a cluster with a
   medical group goes to `test_ood`. A pilot group in such a cluster stops the build, because
   pilot groups are pinned to train/val.
3. **`recipe_dev`.** About 50 groups of non-pilot ID clusters, taken from each domain in
   proportion to its size.
4. **Train/val/test.** For each domain separately, clusters (largest first, in a seeded order)
   go to the allowed split with the largest remaining deficit against 70/9/6/15. Pilot clusters
   may only go to train, `val_tune` or `val_calib`. This keeps each split's domain mix within
   ±3 points of the overall mix.
5. **Variants inherit their group's split.** The schema stores the split on every variant, and
   `check_benchmark` fails the build if it differs from the group's.

Everything is seeded (`SplitConfig.seed`) and independent of input order. Randomness goes
through `purelane_bench.rng.seeded_rng`.

## The append-only manifest

`data/manifests/splits.json` records, for every group, its `cluster_id`, `split` and `status`.

- `assign_splits(candidates, config, previous=manifest)` keeps every existing entry unchanged
  and appends new groups. A new group that joins an existing cluster inherits that cluster's
  split. It is recorded as **dropped, with the reason**, if it would bridge clusters in
  different splits or break a placement rule (for example a medical group joining an ID cluster,
  or a pilot group joining a test cluster).
- `drop_group(manifest, group_id, reason)` marks a group dropped. Its split and cluster stay
  recorded, and a dropped entry never comes back.
- Each revision stores its parent's SHA-256, and the file stores its own. `save_manifest`
  refuses to overwrite a manifest with anything other than a valid successor, and
  `load_manifest` refuses a file whose content doesn't match its hash.
- The split config cannot change between revisions.

## The v1.0 build (2026-10-05)

The first manifest was built from the eleven downloaded sources (`data/manifests/sources.json`,
NQ excluded from passages), with seed 0 throughout:

```bash
purelane-bench load-source <source_id> data/raw/<file or dir> --out data/docs/<source_id>.jsonl
purelane-bench sample-docs --docs data/docs/*.jsonl  # all but nq.jsonl \
    --per-source 4000 --seed 0 --out data/sampled_docs.jsonl          # 28,313 documents
purelane-bench ingest --docs data/sampled_docs.jsonl --out data/candidates.jsonl \
    --report data/ingest_report.json --min-per-domain 150               # 52,844 candidates
purelane-bench select-candidates --candidates data/candidates.jsonl --seed 0 \
    --out data/selected.jsonl                                           # 1,897 groups
purelane-bench split --candidates data/selected.jsonl \
    --manifest data/manifests/splits.json --seed 0 --recipe-dev 50
```

| Domain | train | val_tune | val_calib | test | recipe_dev | test_ood |
|---|---|---|---|---|---|---|
| email | 169 | 22 | 15 | 36 | 8 | 0 |
| policy | 169 | 22 | 15 | 36 | 8 | 0 |
| technical | 169 | 22 | 15 | 36 | 8 | 0 |
| howto | 169 | 22 | 15 | 36 | 8 | 0 |
| qa_forum | 169 | 22 | 15 | 36 | 8 | 0 |
| legal | 120 | 16 | 10 | 26 | 5 | 0 |
| encyclopedic | 101 | 13 | 9 | 22 | 5 | 0 |
| medical | 0 | 0 | 0 | 0 | 0 | 320 |

1,897 groups in 1,752 clusters. Legal has 177 groups, all that LexGLUE yields (its 9,414
sentences in 49 blocks), which is above the 150 minimum but below the ~190 target. No pilot
groups were pinned, because the pilot annotation had not run. Groups that later fail the QA
filters (WP 09) are dropped with a reason, never removed or reassigned.

## E0: what grouped splits prevent

E0 (PLAN §0.1 row 7) shows the reviewer's point with numbers. It uses **train and val only**: the
test splits are never read.

```bash
purelane-bench e0 --groups groups.jsonl --variants variants.jsonl --epochs 3 \
    --eval-share 0.3 --out runs/e0/report.json
```

The same detector configuration is trained twice. The `grouped` arm holds out whole clusters,
as the benchmark does; the `random` arm holds out individual variants, so a passage's clean and
attacked variants usually land on both sides. The report gives each arm's held-out AUPRC, its
`leak_share` (held-out variants whose group also has a training variant; 0 for `grouped`) and
the `inflation`, random minus grouped.

## Attack assets

`split_assets` splits templates and payloads independently of the groups, per style and kind,
and independently of input order:

- seen styles S1–S9: 60/20/20 into train/val/test;
- held-out (H1, H2) and stress/reference styles (X1–X4): `recipe_dev` and `test` only, never
  train or val.

## Leakage helpers

- `novel_segments(train_texts, candidates)`: candidate segments whose normalized text (NFKC,
  case-folded, whitespace collapsed) never occurs in training. This is the novel-sentence slice.
- `filter_external(external, protected)`: external training texts with no near-duplicate in val
  or any test split.

## reviewer checklist (PLAN §0.1) → tests

| Requirement | Test |
|---|---|
| Variants share their group's split | `test_variants_same_split` |
| No cluster or source document across splits | `test_no_cluster_overlap` (Hypothesis) |
| No near-duplicates across splits | `test_no_near_dup_across_splits` (Hypothesis, brute-force Jaccard) |
| Manifest is append-only | `test_manifest_append_only`, `test_append_never_changes_existing_entries` (Hypothesis) |
| Templates and payloads disjoint across splits | `test_templates_disjoint`, `test_asset_split_is_60_20_20_per_style_and_kind` |
| Held-out styles never in train/val | `test_heldout_never_in_train_or_val` |
| Pilot groups never in test | `test_pilot_not_in_test`, `test_fixed_splits_and_pilots` (Hypothesis) |
| Domain mix within ±3 points | `test_stratification_balance` |

**Not here yet:** the test lock (`--split test` requires `--final` and is logged) belongs to the
pipeline CLI (WP 11).
