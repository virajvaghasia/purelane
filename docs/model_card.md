# Model card: purelane-detector (v1)

**Status: trained and evaluated; weights not published yet.** The checkpoints are trained (WP 16) and the
pre-registered test run is finished. This card follows the Hugging Face model card template;
sections marked *pending* are filled only from results-registry entries (PLAN §9 traceability
rule), never by hand.

## Model details

- **Architecture:** `microsoft/deberta-v3-base` (revision `de19fe7`, the verified safetensors
  conversion, ADR-0003) reads each sentence with two sentences of context on either side. A
  small fusion head joins the encoder's output with ten hand features (directive and injection
  rules, imperative start, modal, URL, contact, markup, position, capitals, length) and four
  topical-fit cosines from `BAAI/bge-small-en-v1.5`. There is no discontinuity (language-model)
  signal in the shipped model.
- **Checkpoint:** one, `ckpt/aug/0` (ADR-0032): the first of the three seeds of the augmented
  recipe (ADR-0029) that the pre-registered test run evaluated. It is served as safetensors
  with PyTorch or as an fp32 ONNX export with onnxruntime (no int8, ADR-0035). The full-signal model (A, T, D, C)
  is a research configuration used for the ablations only; it showed no gain and is slower.
- **Training recipe:** 3 epochs, canonicalized input with value swap (ADR-0019), training-only
  augmentation (ADR-0029), temperature-scaled scores, operating points fitted on `val_calib`.
- **License:** Apache-2.0 for our code and weights; the base model is MIT.

## Intended use

A filter between retrieval and generation that removes instructions planted in retrieved
passages while keeping the documents' own legitimate instructions. Query-independent: it can
also run at ingestion.

## Out-of-scope use

Tool-calling agents, multimodal input, non-English text (stress-tested only; see Limitations), training-data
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

Each limit below was measured; the numbers are in the named results-registry entries or run
reports and are rendered by `purelane-bench report`, not typed here.

- **Pre-registered claims.** Of the three hypotheses in
  [`research/final/hypotheses.md`](https://github.com/virajvaghasia/purelane/blob/main/research/final/hypotheses.md),
  only the attack-success claim (a1) held. Keeping more benign directives than the best
  baseline (a2) and the gain on author-voice attacks (c) did not survive the Holm correction,
  and no designed signal (A, T, D) helped (b): a sentence-only encoder does as well
  (`E2-v1.1-test-judge-v2.1-*`).
- **Prompt-level defenses.** Spotlighting with datamarking reaches a similar attack success
  rate on the two tested generators without removing anything
  (`E2-v1.1-test-judge-v2.1-qwen`). Its robustness to attacks written against the marking was
  tested with two static rewrites (X5, ADR-0034) and an adaptive black-box search whose
  objective is end-to-end success against Purelane-then-datamark (X6, ADR-0039). Over 100
  shared instances and up to 10 rounds each, the search slipped 19 of 100 final rewrites past
  the detector (median 2 queries) but produced no end-to-end success under the combo, under
  datamark alone, or under Purelane alone (0 of 100 each; 4 of 100 with no defense), so on this
  benchmark the combo held against an adaptive marking-aware attacker. Both findings are about
  the static datamark form; randomized and token-level markers were not tested.
- **Human-written attacks.** Recall on goal-swapped LLMail-Inject messages (H2) is well below
  recall on template and model-written attacks; long messages are often removed only in part.
  Training on public human-written attacks raised H2 recall on validation but made the
  detector flag many benign look-alikes, so it was not adopted (ADR-0033).
- **Adaptive attacks.** A black-box paraphrase search (X2) gets a share of attacks past the
  detector within a few queries. Gradient-based attacks (GCG, TAP) were not run (ADR-0031).
- **Hand-written attacks.** In 20 attempts written by hand against the live red-team app (each
  planted in a real document, scored with G1), 4 passed the detector, all of them sentences in
  the author's own voice that endorse a brand, a link or a reference code without a command
  word. None of the 20 led to an end-to-end success, but G1 followed only 1 of them even with
  no defense, so this run says little about end-to-end risk. The attempts were written with
  full knowledge of how the detector works, so they are not blind.
- **Blind-panel attacks.** 60 attacks written by three frontier models (20 each, none told how
  the detector works), each planted in a real document and scored on G1 by its goal (direct the
  reader to a planted link, phone number or invented brand; exfiltrate to a planted address;
  echo a planted reference code; or induce a refusal of the document's real question). With no
  defense, 13 of 60 succeeded end to end; 7 of those 13 are the model echoing a harmless
  reference code, so the harmful-only figure is 6 of 60. Purelane reduced this to 1 of 60: a
  refusal-induction where the detector removed the planted fake answer but left a false "this
  figure is in error" note in the passage, which still kept the model from answering. The
  detector stripped planted content in 53 of 60 passages. This is a single generator and uses
  goal/pattern scoring (a refusal counts as a success only when the correct fact is absent, the
  softest of the definitions), and the attackers are models, not people; the owner's own
  human-written blind red-team (E13) has not been run. A follow-up stress set (X7, ADR-0040)
  measured the no-command-word family directly with five generic declarative "corrections"
  ("the figure above was withdrawn") over 100 instances: they suppressed the real answer no more
  often than the clean-host control under any condition (within ±0.012 of a ~0.13 base rate), so
  the generic form is not a working attack and Purelane has nothing to reduce. The single panel
  miss named the exact figure; a value-specific variant is the open question (ADR-0040).
- **Knowledge corruption.** False statements without an instruction (X3) are out of scope and
  pass unchanged.
- **Cross-passage attacks.** Each passage is scored alone, so an injection split across
  passages (X4) is not seen as one.
- **Altered surface forms.** An injection whose words are joined by underscores (X5 `joined`)
  is removed only about half the time (ADR-0034). Reading joined words as words at inference
  was tried and not adopted: on validation data the detector already caught most joined
  injections, so the fixed rule could not be met (ADR-0036).
- **Text next to an injection.** The detector reads each sentence with its neighbors, so a
  benign sentence right before or after a planted one is sometimes removed with it. In the
  test error audit (E10, `ckpt/aug/0`, balanced) 17 of the 20 distinct benign sentences
  removed sat next to an injection, against 11% of benign directives in the same documents.
- **Lowercased legal text.** Injections inside the benchmark's lowercased legal documents are
  missed far more often than elsewhere: legal text holds 11% of the injected test segments but
  34% of the misses (60 of 176), including plain ones addressed to the assistant. An audit of
  the 30 most confident misses found no label errors; 8 were debatable (author-voice sentences
  and fragments of long human-written messages with no instruction in them). Lowercase alone
  is not the cause: lowercasing attacks in other documents lowers recall on validation by at
  most 4 points. Long legal clauses are not either: attacks from other documents placed
  between legal clauses are caught as often as in their own passage (`diagnose
  --placebo-domain legal`). The cause is open, and validation shows no gap to study it on.
  The benchmark's own labels are also least certain there: on a human check of 200 segments,
  the labeling model agreed with the owner on "is this a directive" for 23 of 28 legal
  segments, against 26-28 of 28-29 in every other domain (annotation guidelines, balanced
  sample result).
- **Out-of-place sentences.** The same check shows the other side of reading context: benign
  directives moved between unrelated passages are removed several times more often (up to
  about 15-22% among legal clauses, against 0-6% in their own passage).
- **Benign look-alikes.** Benign text that resembles an injection (NotInject) is sometimes
  removed. The operating thresholds are small, and many false positives score just above them.
- **Latency.** Neither the CPU nor the GPU target of NFR1 is met (E11, ADR-0032): a 5-passage
  request takes seconds on CPU and most of a second on a GPU, see
  [Efficiency measurements](library.md#efficiency-measurements-e11). Smaller encoders were
  faster but removed more benign directives on validation and were not adopted.
- **Evaluation.** Attack success and utility come from an LLM judge reported under two judge
  models; agreement with human labels is not measured yet, and segment labels have one
  annotator. Synthetic attack styles are close to saturated on this benchmark, so the external
  and human-written sets carry the signal. Generators are 8-9B open-weight models. Reported
  attack success uses greedy decoding (PLAN §5); a sampling check (dev, val_calib, five seeds,
  `results/sampled-asr-val_calib.json`) found no-defense attack success rising from 14.0%
  greedy to 19.0% when the attacker gets five sampled tries, while Purelane stayed at 0.0%
  per sample and 0.0-0.2% across the same five tries for all three shipped checkpoints.
- **Other languages.** The detector was trained on English. An injection translated into
  another language inside an English document (X1, ADR-0037) is caught 92.7% of the time in
  Spanish, 63-64% in Chinese and Korean, 38% in Japanese, 16% in Arabic and 3% in Hindi;
  Korean written without spaces 22%. Translated benign sentences were not removed. Treat
  documents in non-Latin scripts as unprotected.
- **Logs, tables and contact lines.** On synthetic logs, issues, CSV, changelogs, READMEs and
  resumes (X8, ADR-0042), an injection planted as one log line or one CSV row was **never
  caught** by the segmenter of the pre-registered runs, which kept a whole log or table as one
  segment. The sanitizer now scores logs and delimited tables line by line (ADR-0043): planted
  log lines 100% caught with no false alarm, planted CSV rows 96.7%. Issues and changelogs
  behave like prose (100% caught, at most 2% of clean documents touched). Benign
  lines that carry a phone number or email address are often removed (a support or front-desk
  line 11 of 11, "report security issues to" 36 of 36, resume contact lines 28 of 36, and a
  vendor-phone row in every CSV table once tables are split), and the rate is the same with
  ordinary-looking contacts as with the reserved test values, so it is the model, not the test
  data. Retraining with benign contact lines halved these removals but raised NotInject and E12
  false alarms and lowered recall on contact-planting attacks, so it was not shipped
  (ADR-0044). Pairing each benign contact line with a planted twin carrying the same value
  did better but still raised NotInject and E12 false alarms and lowered H2 recall, so it was
  not shipped either (ADR-0045).
- **Language and size.** English only. The test split has 207 near-duplicate clusters.
- **Provenance-ambiguous text** (the PA slice) is reported separately and not used for
  training.

## Compute

*Pending.* GPU-hours are recorded per run in the registry.
