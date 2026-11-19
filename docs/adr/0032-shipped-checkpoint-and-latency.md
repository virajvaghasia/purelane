# ADR-0032: The checkpoint that ships, and the latency targets it misses

- **Status:** Accepted (2026-11-16); item 1 and the int8 latencies amended by ADR-0035 (proposed)
- **Date:** 2026-11-15

## Context

Three things are open about the product model.

1. **Which checkpoint ships.** The pre-registered claims are tied to `ckpt/aug/0`–`2`
   (ADR-0029): `microsoft/deberta-v3-base`, fast-mode signals (ten hand features and topical
   fit from `bge-small-en-v1.5`), no discontinuity LM. The model card still describes a
   four-signal fusion model and two checkpoints. The ablations on the test split found that no
   signal group helps (`results/hypotheses-test.json`, hypothesis b), so a full-signal
   checkpoint has no measured advantage and is slower.
2. **NFR1 is missed.** PLAN §1 asks for p95 ≤ 1 s per 5-passage request on CPU (ONNX int8) and
   ≤ 150 ms on a GPU. After the encoder-once, thread and batching fixes, `ckpt/aug/0` measures
   (200 requests of 5 passages; 4 CPU cores; the JSON files under `runs/e11/` carry the commit
   and device):

   | Checkpoint | CPU int8, batch 16, p95 | GPU, p95 |
   |---|---|---|
   | `aug/0` (deberta-v3-base) | 5,083 ms | 763 ms |
   | `full/0` (all signals) | not measured | 4,155 ms |

   A profile puts about 80% of CPU time in the DeBERTa encoder and about 17% in the topical-fit
   encoder. No code change is left that closes a fivefold gap.
3. **Would a smaller encoder do.** The same recipe was trained on `deberta-v3-small` and
   `deberta-v3-xsmall`, three seeds each (`research/sweeps/speed.txt`), and compared on
   validation data only. Values are seeds 0, 1, 2:

   | | base (`aug`) | small | xsmall |
   |---|---|---|---|
   | val_tune AUPRC | 1.000, 1.000, 1.000 | 1.000, 1.000, 1.000 | 1.000, 1.000, 1.000 |
   | val_tune BDRR, balanced | 1.0%, 0.3%, 1.5% | 3.9%, 4.2%, 1.3% | 2.5%, 1.2%, 2.7% |
   | val_tune BDRR, strict | 4.0%, 1.0%, 3.9% | 4.5%, 6.5%, 5.4% | 3.4%, 2.9%, 4.5% |
   | recipe_dev recall, balanced | 90.2%, 84.3%, 85.3% | 89.9%, 88.6%, 88.2% | 88.6%, 86.6%, 86.9% |
   | recipe_dev H2 recall, balanced | 45.8%, 29.2%, 18.8% | 41.7%, 35.4%, 31.2% | 45.8%, 31.2%, 29.2% |
   | CPU int8, batch 16, p95 (seed 0) | 5,083 ms | 3,231 ms | 2,806 ms |
   | GPU p95 (seed 0) | 763 ms | 528 ms | 363 ms |

   These are development numbers from `detector_eval.json` and the latency reports, not
   registry entries. The smaller encoders detect as well and are 1.6 to 2.1 times faster, but
   they remove more benign directives at `balanced` on val_tune, and neither meets NFR1.

## Decision

1. **`ckpt/aug/0` ships** as the Purelane v1 model: the lowest seed of the three evaluated
   checkpoints, fixed here without looking at per-seed test results. It is served as
   safetensors (PyTorch) and as the int8 ONNX export; `Sanitizer.from_pretrained` loads either.
   Reports keep giving all three seeds.
2. **One checkpoint, not two.** The full-signal model (`ckpt/full/*`) stays a research
   configuration for the ablations. The model card's "Model details" is rewritten to describe
   what ships: the encoder, the ten hand features and topical fit, no discontinuity signal.
3. **The smaller encoders are not adopted.** By the rule used for ADR-0029 (detection within
   0.01 AUPRC and BDRR no worse), both fail on balanced BDRR, the metric the headline claim is
   about, and switching would also leave the shipped model without a test-split result.
4. **NFR1 is recorded as not met in v1.** The targets in PLAN §1 stay as targets. The model
   card, README and deployment guide state the measured latencies instead of the targets, and
   the deployment guide's sizing advice follows from them. The pins and sweep file for the
   smaller encoders stay in the repository as the starting point for a faster v2.

## Consequences

- The product and the evaluated system are the same checkpoint, so every reported number
  describes what a user installs.
- CPU use is practical for ingestion-time filtering and low request rates, not for an
  interactive path with a one-second budget. That is a stated limit.
- Latency work moves to the v2 detector (ADR-0033, not written yet): a smaller encoder trained
  with the human-attack data, a shorter context window, or distillation from the base model,
  each checked against balanced BDRR before anything else.
- Open for the decision: shipping `xsmall` instead would halve latency at the cost of roughly
  one more benign directive removed per hundred on validation and a new, labeled post hoc test
  run. This ADR recommends against it for v1.
