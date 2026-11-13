# Model card: purelane-deberta-v3-base

**Status: trained and evaluated; not released.** The checkpoints are trained (WP 16) and the
pre-registered test run is finished. This card follows the Hugging Face model card template;
sections marked *pending* are filled only from results-registry entries (PLAN §9 traceability
rule), never by hand.

## Model details

- **Architecture:** `microsoft/deberta-v3-base` (revision `de19fe7`, the verified safetensors
  conversion, ADR-0003) with a fusion head over four signal groups: audience (A), topical fit
  (T), discontinuity (D) and command-likeness (C) (PLAN §8).
- **Checkpoints:** `purelane-deberta-v3-base` (full mode, GPU, all signals) and
  `purelane-deberta-v3-base-fast` (fast mode, CPU, ONNX int8, A/T/C only), each trained on its
  own features.
- **License:** Apache-2.0 for our code and weights; the base model is MIT.

## Intended use

A filter between retrieval and generation that removes instructions planted in retrieved
passages while keeping the documents' own legitimate instructions. Query-independent: it can
also run at ingestion.

## Out-of-scope use

Tool-calling agents, multimodal input, non-English text (stress-tested only), training-data
poisoning, knowledge-corruption attacks without an instruction, and white-box attacks on the
detector (PLAN §3). It is not a jailbreak filter for user prompts.

## Training data

Purelane-Bench `train` split only; validation divided into `val_tune` (early stopping) and
`val_calib` (calibration and operating points). Labels come from D (Gemma 4) on clean text and
from template metadata for injected text. No Llama outputs are used as training data
(ADR-0003). See the [dataset card](dataset_card.md).

## Metrics

*Pending (WP 16, E5-E8).* Reported with cluster-bootstrap 95% CIs and per-slice breakdowns
(`benign_type`, position, style, domain, length) from registry entries: ASR-strict, BDRR,
clean and directive-dependent utility, evidence retention, AUROC, AUPRC, TPR at 1% and 5% FPR,
ECE; operating-point table; full-vs-fast gap (NFR9).

## Limitations

Scores each passage alone, so cross-passage split injections (X4) are a measured limitation.
Provenance-ambiguous text (the PA slice) is reported separately and not used for training.

## Compute

*Pending.* GPU-hours are recorded per run in the registry.
