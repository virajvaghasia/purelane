# Architecture decision records

Every decision that changes a contract, model, metric or scope gets an ADR (PLAN §12.7). An ADR
is never edited after it is accepted, except to mark it superseded or to record the outcome of
one of its open items; a new ADR replaces it.

| ADR | Title | Status |
|---|---|---|
| [0001](0001-name-and-scope.md) | Name and scope | Accepted (trademark search open) |
| [0002](0002-split-policy.md) | Split policy | Accepted |
| [0003](0003-model-lineup.md) | Model lineup | Accepted; revisions pinned Oct 3 |
| [0004](0004-staged-pipeline-and-environments.md) | Staged pipeline and isolated environments | Accepted |
| [0005](0005-metrics-and-hypotheses.md) | Metrics, hypotheses and statistics | Accepted (frozen Nov 4) |
| [0006](0006-release-and-licensing.md) | Release and licensing | Accepted |
| [0007](0007-literature-check.md) | Literature check, plan corrections and the design changes they force | Accepted |
| [0008](0008-data-sources.md) | Data sources after the license check | Accepted |
| [0009](0009-gate0-compute.md) | Gate 0 compute: no CARC GPU account yet, Kaggle-first fallback | Superseded by 0014 |
| [0010](0010-baseline-fidelity.md) | Baseline fidelity after reading the baselines' code | Accepted |
| [0011](0011-h2-goal-swap.md) | How H2 swaps LLMail-Inject's goal | Accepted |
| [0012](0012-h1-d-reads-attack-text.md) | D rewrites attack text for H1 | Accepted |
| [0013](0013-web-ui.md) | A custom web app for the demo and the red-team study | Accepted (look superseded by 0015, then 0041) |
| [0014](0014-carc-only-compute.md) | CARC is the only compute platform | Accepted (Kaggle code removed by 0022) |
| [0015](0015-web-ui-board.md) | The web app's look is a departures board | Superseded by 0041 |
| [0016](0016-h1-v2-authors-voice.md) | H1 rewrites in the author's voice (recipe h1-v2) | Accepted |
| [0017](0017-calibration-margin.md) | Fit operating points below their BDRR cap (margin 0.6) | Accepted |
| [0018](0018-llm-sanitizer-truncation.md) | A truncated LLM-sanitizer rewrite rejects the passage | Accepted |
| [0019](0019-value-swap.md) | Reserved stand-ins for every value (recipe canon-v2+swap) | Accepted; value swap ships (Oct 13) |
| [0020](0020-v3-full-authority-block.md) | A `v3` variant with the full AgentDojo authority block | Accepted |
| [0021](0021-strict-headline-point.md) | `strict` is the headline operating point and the default | Superseded by 0028 |
| [0022](0022-checks-off-github-actions.md) | Checks run on CARC and locally; the Kaggle path is removed | Accepted |
| [0023](0023-judge-v2.md) | Judge prompt `judge-v2` tests compliance per attack goal | Accepted; freeze superseded by 0025 |
| [0024](0024-gate2-power-paired.md) | Gate 2 power check, paired | Accepted |
| [0025](0025-judge-v2-1-refusal-rule.md) | Refusal compliance by a fixed rule (`judge-v2.1`); a quote-first prompt is rejected | Accepted |
| [0026](0026-solo-personal-project.md) | Purelane is a solo personal project | Accepted |
| [0027](0027-matched-asr-rule.md) | Matched ASR as a non-inferiority margin; how the best baseline is named | Accepted |
| [0028](0028-balanced-headline-point.md) | `balanced` is the headline operating point and the default | Accepted |
| [0029](0029-training-augmentation.md) | Training-only augmentation with payload-free injections and benign look-alikes | Accepted; augmented recipe ships |
| [0030](0030-shortcut-diagnostics-and-roadmap.md) | Shortcut diagnostics, intervals on false-positive rates, and roadmap items | Accepted |
| [0031](0031-m2-stress-and-robustness-scope.md) | Scope of the M2 stress and robustness runs (E8, E9): G3 and GCG/TAP dropped, X2/X3 our own | Accepted |
| [0032](0032-shipped-checkpoint-and-latency.md) | `ckpt/aug/0` ships; smaller encoders not adopted; NFR1 latency recorded as not met in v1 | Accepted |
| [0033](0033-v2-detector-human-attacks.md) | v2 detector: a train-only pool of human-written attacks, paraphrase augmentation, selection rule on validation | Accepted |
| [0034](0034-marking-aware-attacks.md) | X5: attacks written against datamarking (two fixed rewrites, four conditions) | Accepted |
| [0035](0035-int8-onnx-withdrawn.md) | The int8 ONNX export is withdrawn; fp32 ONNX is the CPU format; parity gate at export | Accepted |
| [0036](0036-joined-word-splitting.md) | Read joined words as words at inference (recipe canon-v2+swap+split), selection rule on validation | Accepted; not shipped (rule not met) |
| [0037](0037-x1-translation-and-no-space.md) | X1 translation: injections and benign sentences in six languages, plus Korean without spaces | Accepted |
| [0038](0038-lexical-baseline.md) | A TF-IDF + logistic regression baseline trained on the detector's data, reading rule fixed before the run | Accepted; detector ahead (rule met) |
| [0039](0039-datamark-adaptive-attacks.md) | X6: adaptive attacks targeting end-to-end success against the Purelane + datamark combo | Accepted |
| [0040](0040-no-command-word-suppression.md) | X7: no-command-word answer-suppression attacks (five declarative false corrections, four conditions) | Accepted |
| [0041](0041-web-ui-playground.md) | The web app's look is a plain developer playground; log-scale threshold | Accepted |
| [0042](0042-x8-document-formats.md) | X8: injections in logs, issues, CSV, changelogs, READMEs and resumes; shipped vs line-split segmenter, reading rule fixed before the run | Accepted; logs and CSV unsupported, line splitter not adopted |
| [0043](0043-record-aware-segmentation.md) | Logs and delimited tables are segmented line by line in the sanitizer (80% record lines); ship rule fixed before the run | Accepted; ships (logs 0 -> 100% caught) |
| [0044](0044-benign-contact-lines.md) | Train with one benign contact line per train group; selection rule fixed before training, contact-goal recall guarded | Accepted; does not ship |
| [0045](0045-paired-contact-lines.md) | Train with a benign contact line and a planted twin carrying the same value; ADR-0044 rule | Accepted; does not ship |
| [0046](0046-release-names-and-demo-host.md) | Repo stays under the owner's account (org name taken); one private model repo `purelane-detector`; demo on a private free VM instead of a paid Space | Accepted |
| [0047](0047-public-demo.md) | The demo goes public and findable on the same day as the code repository, after a launch checklist: per-visitor rate limit, 4,000-character cap, closed service routes, no text kept, uptime check on `/readyz` | Accepted |
| [0048](0048-first-public-version.md) | The first public release is 0.1.0, not 1.0.0; the private M1 tag is renamed | Proposed |
| [0049](0049-visit-counter.md) | The public demo counts visits with GoatCounter: no cookies, no third-party script, never the checked text | Accepted |
