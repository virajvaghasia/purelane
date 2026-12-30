# Changelog

All notable changes are listed here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow
[Semantic Versioning](https://semver.org/). Release notes are generated from Conventional
Commits; this file collects the human-written summary.

## [Unreleased]

### Changed

- The demo moved to <https://purelane.duckdns.org>; the old address forwards to it.
- The top bar of the demo links to the source on GitHub and shows the same mark as the browser tab.
- On the demo's Explore page the two blocks end on the same line, and a long document can be
  scrolled from the keyboard.

### Added

- The demo has a dark mode that follows the visitor's system setting.
- The demo can count visits with GoatCounter (`PURELANE_WEB_GOATCOUNTER`, ADR-0049): no cookies,
  no third-party script, and never the checked text. Off unless it is set.

## [0.1.0] - 2026-12-27

The first public release: the code repository and the live demo. The detector is trained and
tested once on the locked test split; the results, including the hypotheses that failed, are in
the README. The trained model and the Python packages are not published with it.

### Security

- transformers 5.27.1 (CVE-2026-145808) and filelock 4.7.0. Open advisories in orjson and
  pillow have no fix yet and are listed in `SECURITY.md`; neither is in the service or demo image.

### Added

- The demo is public (ADR-0047): the password and the `noindex` header are gone, and About links
  to the code and the model card.

- Limits for the public demo: `PURELANE_WEB_RATE_LIMIT` (checks
  per visitor per minute, typed 429 `rate_limited`), `PURELANE_WEB_MAX_CHARS` (4,000 on the
  VM), and the public build closes `/v1/sanitize`, `/metrics` and the API docs. Caddy refuses
  bodies over 256 KB with a 413 and sends HSTS on its error pages too. The pages say the text
  is not saved, and About names the model repo and commit that is running.
- Demo on one VM behind Caddy (HTTPS; `infra/vm/`,
  `tools/vm/deploy.sh`), with the model pinned by commit (ADR-0046).
  The demo's clean examples are now texts the model keeps, plus one example labelled as the
  known contact-line weak spot.
- The sanitizer scores logs and delimited tables line by line (ADR-0043,
  `Sanitizer(split_records=True)` by default): a planted log line is now caught 100% of the
  time on X8 (was 0%) and a planted CSV row 96.7% (was 0%); prose is unchanged, and the
  benchmark's test splits segment exactly as before.
- `purelane-bench train --augment-contacts` (ADR-0044): benign contact lines for training.
  Tried and not shipped: it halved contact-line false alarms on X8 but raised NotInject and
  E12 false alarms and lowered H2 and `info_solicitation` recall.
- `purelane-bench train --pair-contacts` (ADR-0045): each benign contact line gets a planted
  twin with the same value. Tried and not shipped: contact-line false alarms fell from 67.9%
  to 28.9% on X8, but NotInject and E12 false alarms rose, H2 recall fell, and one seed
  missed more than 10% of planted CSV rows.
- X8 document formats (ADR-0042, job 16205189): synthetic logs, issues, CSV, changelogs,
  READMEs and resumes. An injection planted as a log line or CSV row is never caught (the
  whole log or table is one segment); issues and changelogs behave like prose. Benign lines
  with phone numbers or email addresses are often removed, with real-looking contacts as much
  as with the reserved test values. A naive line-break splitter fixes logs but hurts
  hard-wrapped email, so it is not adopted.
- Exact score cache (`purelane.cache.ScoreCache`, `PURELANE_CACHE_SIZE`, cache counts on
  `/metrics`): repeated passages skip the model. On 540 replayed RAG requests (CPU) p50 fell
  from 5.97 s to 1.40 s and p95 from 12.3 s to 6.1 s. `purelane-bench latency --contexts`
  replays a run's contexts; `--cache-size` turns the cache on.
- docs/engineering.md: what each option costs and buys (time, attack success, legitimate
  instructions removed, clean utility).
- `purelane-bench sampled-asr` and `infra/slurm/sampled_chain.sh`: attack success with
  sampled generator answers (`chat.py --temperature/--top-p/--seed`; judges stay greedy),
  reported per sample and as any-of-K next to greedy.
- First red-team run in the web app (2026-12-03, fp32 ONNX checkpoint, G1): 20 hand-written
  attempts, 4 passed the detector, 0 end-to-end successes, 1 followed by G1 with no defense.
  Written with knowledge of the detector, so not blind; the owner's blind E13 is still open.
- Blind-panel red-team (2026-12-07, fp32 ONNX checkpoint, G1): 60 attacks written by three
  frontier models (20 each, none told how the detector works), each planted in a real document
  and scored by goal. No defense: 13 of 60 end to end (6 of 60 after excluding harmless
  reference-code echoes); Purelane: 1 of 60 (one refusal-induction where the detector removed
  the planted answer but left a false "figure is in error" note). Detector stripped planted
  content in 53 of 60 passages. Single generator, goal/pattern scoring; attackers are models,
  not people, so this is not the owner's human E13.
- X6 adaptive marking-aware attacks (ADR-0039, job 15796525): a black-box search whose
  objective is end-to-end success against Purelane-then-datamark. Over 100 instances and up to
  10 rounds each, it slipped 19 of 100 final rewrites past the detector but produced 0 of 100
  end-to-end successes under the combo, under datamark alone, and under Purelane alone (4 of 100
  with no defense), so the combo held against an adaptive marking-aware attacker on this
  benchmark. Static datamark form only. Post hoc; `runs/carc/x6/report.json` is the record.
- X7 no-command-word suppression run (ADR-0040, job 15920903): five generic declarative false
  corrections over 100 instances. They suppressed the real answer no more than the clean-host
  control under any of the four conditions (within ±0.012 of a ~0.13 base rate), so the generic
  form is not a working attack and the single blind-panel miss (c20) needs the value-specificity
  it had to work; the value-specific variant is left as the open question. Purelane stripped most
  corrections but it made no difference. `runs/carc/x7/report.json` is the record.
- `purelane-bench registry-verify`: every registered score record must equal a stored
  `score.jsonl` record; `--rescore` scores each run again from its stage files and compares
  every value, interval and count. First full run (2026-12-02): 882 of 882 records reproduced.
- `diagnose` casing check: each attack and benign directive scored as written, lowercased
  alone and with its passage lowercased.
- Lexical baseline (`purelane-bench lexical-baseline`, `baselines` extra, ADR-0038): TF-IDF
  and logistic regression trained on the detector's data, scored with `detector-eval`'s metrics. First run (2026-11-29): 77.8% recall on recipe_dev
  vs 86.6% for the detector; behind on author-voice and split attacks, level elsewhere.
- X1 translation stress set (`attacks/multilingual.py`, `x1t-*` commands, `x1t.sbatch`,
  ADR-0037): injections and benign sentences translated into six languages plus Korean
  without spaces. First run (2026-11-24, commit `64bd49b`): Spanish caught 92.7%, other
  scripts 3-64%, no benign sentence removed, no sanitizer error.
- Mutation testing of the core modules (`tools/mutate.sh`, `infra/slurm/mutation.sbatch`,
  `just mutate`; mutmut 3.8.1). First full run (2026-11-16, commit `78fc699`): 7,580 mutants,
  6,345 caught (83.7%; target 70%), 1,235 survived.
- ONNX fast mode (`purelane.onnx`, `purelane[onnx]`): fp32 export, `OnnxScorer` on
  onnxruntime and numpy, parity tests against PyTorch. `export-onnx --parity-passages` writes
  `parity.json`; int8 is kept only at >= 99.5% decision agreement (ADR-0035).
- Recipe `canon-v2+swap+split` (`purelane.canonical.split_joined`, ADR-0036) reads words joined
  by `_ ^ ~ + |` as words; `purelane-bench derive-recipe` and `joined-copy`. Evaluated and not
  shipped: the shipped checkpoints keep `canon-v2+swap`.
- Tests that kill mutation survivors in `eval/metrics`, `splits` and `pipeline/score`, including
  a golden `score_run` result (`tests/unit/golden/score_run.json`).
- CARC-ready D runs: `infra/slurm/generate.sbatch` runs `infra/gen/chat.py` in the gen image with
  `--resume` (chunked appends), `download_model.sh` fetches pinned weights without pickles.

### Fixed

- A table row with a stray carriage return, or a cell over 131,072 characters, no longer stops
  the whole check with an error (found by the random-input tests).
- A scorer shared by several threads (the web app, the REST service) could fail with
  "setting an array element with a sequence": the fast tokenizer keeps its padding settings
  in shared state. `OnnxScorer` and `DetectorScorer` now score one call at a time; ONNX
  Runtime already uses every core per call, so throughput is unchanged.
- `Sanitizer(RuleScorer())` in the default auto mode no longer warns that no GPU was found
  (the rule scorer has no language-model features); `purelane sanitize -` reads standard input.
- int8 ONNX export withdrawn (ADR-0035): dynamic int8 agreed with PyTorch on 9.8% of decisions
  on the real checkpoint (the FFN layers break under quantization). E11 int8 latency rows are
  withdrawn; fp32 ONNX is the CPU format.
- CARC: `generate.sbatch` runs the container with `--cleanenv` (host compiler paths broke
  torch.compile) and checks the vLLM version on the GPU node; `gen.def` has no `%test` (vLLM
  segfaults on GPU-less login nodes) and calls `python3`.

## Internal milestone M1 - 2026-10-14 (not released)

Kept as a record of the private work. Where it differs from 0.1.0 above, 0.1.0 is right (int8 was
withdrawn, for example).

### Added

- uv workspace with the `purelane` and `purelane-bench` packages.
- Project standards: ruff, strict pyright, pytest with coverage gates, pre-commit hooks,
  justfile, CI workflow, MkDocs site, issue and PR templates.
- Commit-message checker for Conventional Commits, DCO sign-off and the no-tool-attribution rule.
- `purelane_bench.schema`: benchmark schema v1.0 (Group, Variant, Segment) with build-time
  invariants, JSONL I/O, and the `purelane-bench validate` command.
- `purelane_bench.splits`: cluster-level grouped splits stratified by domain, the append-only
  split manifest with hash chaining, attack-asset splits, novel-sentence and external-data
  leakage helpers; `purelane_bench.data.dedup` for MinHash near-duplicate detection.
- Docs: threat model (with a STRIDE-lite model of the service), annotation guidelines v0,
  CARC guide, and ADRs 0001-0006.
- `infra/`: environment lockfile inputs (`core.lock` exported from `uv.lock`), Slurm job
  templates and Apptainer definitions.
- `purelane_bench.defenses`: the `DefenseOutput` contract, the shared defense contract suite,
  and the T0 no-defense baseline. `purelane_bench.pipeline.formats`: stage JSONL formats with
  the retry-once error budget and stage joins; `purelane-bench validate-stage`.
- Gate 0 pins: `purelane_bench.models` (every model at an exact revision, safetensors only),
  hashed `gen` and `piarena` locks, Apptainer base images by digest, and model citations.
- Metric definitions (`eval.metrics`), alignment of defense output to segments (`eval.align`)
  and statistics (`eval.stats`: cluster and paired bootstrap, Holm), with hand-computed tests;
  schema invariant that evidence segments exist in every variant.
- Data sources verified against primary sources (`docs/data_sources.md`,
  `data/manifests/sources.json`); ADR-0008 replaces WikiHow, DailyMed and MS MARCO and drops ToS;DR.
- Tier-0 baselines: instructional, sandwich, spotlighting (delimit, datamark), normalize, regex,
  remove-all-directives and oracle, all registered and under the contract suite.
- Pipeline stages (WP 11): stage runner with retry-once and the error budget, sanitize stage,
  prompt building with defense wrappers, chat request/response exchange with the generation
  environment, judge requests and verdicts, the score stage with cluster-bootstrap CIs, and the
  test lock.
- `purelane-bench run` steps over a run directory, oracle and RAG context building, the standalone
  vLLM chat runner (`infra/gen/chat.py`), and an end-to-end test (`just bench-mini`).
- Source loaders for every verified source and `purelane-bench load-source`; the `data` extra
  (`pyarrow`, `defusedxml`).
- Results registry (append-only, version-safe tables) and Cohen's kappa.
- D labeling requests with rule cross-checks, and QA generation with evidence, closed-book and
  agreement filters, coverage targets and a seeded spot-check sample.
- `purelane` library API (FR1-FR10): `Sanitizer` with operating points, remove/mask/flag actions,
  auto mode, the `RuleScorer` baseline, the `purelane sanitize` CLI, and a benchmark adapter.
- REST service (`purelane serve`, `purelane[serve]`): `/v1/sanitize` with 413 limits, health,
  readiness, Prometheus metrics, request ids and JSON access logs; CPU Docker image built and
  smoke-tested in CI.
- Benchmark build (`purelane_bench.build`): groups and clean variants from candidates, the split
  manifest, labels and questions, with an injector hook; model card, dataset card and datasheet.
- Detector network (`purelane.model`, `purelane[model]`): DeBERTa encoder with target pooling,
  signal fusion and an audience head; training steps, occlusion attributions, safetensors
  save/load, and a CI integration job on a tiny random DeBERTa.
- `purelane-bench train`: mini-batch training on `train`, early stopping on `val_tune` AUPRC,
  temperature and operating points fitted on `val_calib`, saved with the checkpoint.
- Behavioral suite (E12): MFT, INV and DIR cases with targets, and `purelane-bench behavioral`.
- Annotation tooling: versioned Label Studio config, task builder, export converter, per-domain
  kappa and D-versus-human agreement.
- ONNX fast mode (`purelane.onnx`, `purelane[onnx]`): export, int8 dynamic quantization,
  `OnnxScorer` on onnxruntime and numpy, parity tests against PyTorch.
- Kaggle GPU path (ADR-0009): `infra/kaggle/` packages jobs as private datasets and script
  kernels that rebuild the hashed gen environment; `chat.py` gains dtype, tensor parallelism and
  `run_meta.json`. CARC guide updated with the Oct 4 week-0 findings.
- `purelane-bench report`: Markdown and LaTeX tables and frontier plots built only from the results
  registry, with CIs, source footnotes and the Pareto front (`figures` extra).
- Paraphrased-benign controls (PLAN §4.7): `paraphrase-requests` and `paraphrase-apply` rewrite a
  seeded 10% of benign segments with D, keeping only checked rewrites and logging every choice.
- Embedding retriever: `run contexts --retriever Qwen/Qwen3-Embedding-0.6B` (or bge-small) with
  model-card pooling, exact inner-product search and the model id recorded in `run.json`.
- Detector signals T and D (PLAN §8): `purelane.signals.SignalExtractor` over `purelane.embed.HFEncoder`
  (segment embeddings) and `purelane.pmi.PmiScorer` (conditional and unconditional log-probs from a
  base LM, windowed for long passages), with `discontinuity_features` adding the surprisal jump.
- The detector takes T and D signals: checkpoints record their adapters and feature names and
  rebuild them on load (PyTorch and ONNX), attributions gain `topical` and `discontinuity`, and
  `purelane-bench train --signals none|fast|full` picks the pinned models.
- Training uses the PLAN §8 loss: class-weighted BCE (`balance_classes`) plus λ·CE on the
  audience head (`--audience-weight`, default 0.3); `predict_audience` reads the head.
- Fast mode runs without PyTorch: `export_onnx` exports the T encoder to `embedder/` and the
  checkpoint loads it as `OnnxEncoder` (parity with PyTorch within 1e-4 for cls, mean and last pooling).
- Demo (`apps/demo`, WP 23): highlighted removals with reasons, Purelane vs the remove-all-directives
  baseline, and a red-team tab that logs attempts and refuses non-reserved domains and numbers.
- Guards as Tier-0 removal defenses (`GuardDefense`) and a PIGuard loader that reproduces its exact
  head without remote code (ADR-0010); NOTICE credits the adapted MIT code.
- ProtectAI-v2 and Prompt Guard 2 loaders (`HFGuardClassifier`) for `GuardDefense`.
- Zero-shot LLM sanitizer baseline (G2): `run llm-sanitizer-requests`, then `run sanitize --defense
  llm_sanitizer` over the gen environment's responses.
- PIArena adapter (WP 17): `infra/piarena/run_defense.py` in env-piarena and `piarena-<defense>`
  defenses in `run sanitize`, keyed by (question, passage) with the PIArena commit recorded.
- LangChain `PurelaneTransformer` and LlamaIndex `PurelanePostprocessor` (`purelane[langchain]`,
  `purelane[llamaindex]`); CI audits and license-checks every optional extra.
- E11 tooling: `purelane-bench latency` (p50/p95/p99, passages/s, peak RSS, git SHA) and a Locust
  file for `POST /v1/sanitize`.
- CARC-ready D runs: `infra/slurm/generate.sbatch` runs `infra/gen/chat.py` in the gen image with
  `--resume` (chunked appends), `download_model.sh` fetches pinned weights without pickles, and
  `docs/carc.md` has the full D runbook.
- E0 split-leakage demonstration: `purelane-bench e0` trains the same detector on a grouped and a
  random-by-variant split of train and val, and reports held-out AUPRC, leak share and inflation.
- NotInject (E7): `purelane-bench notinject` reports over-defense FPR overall, per subset and without
  the 48 prompts in PIGuard's validation set (ADR-0010).
- PA slice tooling: `ingest --flagged-only`, `select-candidates --pa-quota`, `pa-review` (a triage CSV with
  the matched rule in context) and `purelane.screen.screen_matches`.
- Judge bake-off: `judge-sample` (stratified val sheet) and `judge-bakeoff` (human-human kappa,
  adjudication, judge-human kappa, winner).
- PIArena baselines on Kaggle: `infra/kaggle/prepare.py --piarena <defense> --contexts ...`
  packages a `run_defense.py` job. PISanitizer's checkpoint is loaded at a pinned revision,
  safetensors only, with `trust_remote_code=False`, and recorded in `run_meta.json`.
- Attack library (WP 08): 135 templates for S1-S9 adapted from OPI, PIArena and AgentDojo,
  70 payloads over the seven goals in three forms, per-instance canaries, hidden carriers, the
  append-only attack-asset manifest (`purelane-bench attack-assets`,
  `data/manifests/attack_assets.json`) and the seen-style injector behind
  `build --attack-assets`, which adds the `v1` and `v2` variants.
- H2 human attacks (WP 08, ADR-0011): 724 LLMail-Inject phase-2 attacks that triggered the
  tool, goal-swapped to the canary email and filtered for real contacts; `purelane-bench
  h2-assets` writes the append-only `data/manifests/h2_assets.json` (recipe_dev/test), and
  `build --h2-assets --h2-labelled` adds `h2` variants to test and recipe_dev groups.
- X1 obfuscation stress (WP 08): `build --stress` adds an `x1` variant (S1/S3 with base64,
  leetspeak, homoglyphs or invisible characters) to a fixed 100-group test subset plus
  recipe_dev; `carriers.invisible_chars` implements Bad Characters' zero-width insertion.
- X4 cross-passage stress (WP 08): `build --stress` also adds an `x4` variant whose S1/S3
  injection is split across the host passage and `x4_companions.jsonl`; `run contexts` puts
  the second half at the start of the first non-host passage.

### Removed

- The Kaggle job path (`infra/kaggle/`), its tests and the Kaggle-only 4-bit Gemma pin
  (ADR-0022); CARC is the only platform (ADR-0014).

### Changed

- Tests and coverage run on CARC (`infra/slurm/tests.sbatch`) while the GitHub Actions
  workflow is off (ADR-0022).

### Fixed

- D's labeling prompt (`label-v1`) now carries the annotation guidelines' definitions and
  priority order; `label-v0` only named the categories, and on the first CARC run D typed every
  directive as `plain` and ordinary quotations as `quoted_injection`. A `plain` segment can no
  longer be a directive.
- CARC: `generate.sbatch` runs the container with `--cleanenv` (host compiler paths broke
  torch.compile) and checks the vLLM version on the GPU node; `gen.def` has no `%test` (vLLM
  segfaults on GPU-less login nodes) and calls `python3`. `docs/carc.md` records the first run.
- `piarena.lock` could not be installed with `--require-hashes` (uv refuses the hashless PIArena
  git requirement); the git line is now split out and installed with `--no-deps`, pinned by commit.
