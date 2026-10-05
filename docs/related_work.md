# Related work: what the closest methods' papers and code actually do

Reviewed 2026-10-05 by reading each paper **and** its official code at a pinned commit (no
models were run). This complements the citation check ([ADR-0007](adr/0007-literature-check.md)),
which verified bibliographic data and specific claims; the decisions this review forces are in
[ADR-0010](adr/0010-baseline-fidelity.md). Positioning is in [positioning.md](positioning.md).

| Work | Code read | What it does | What matters for Purelane |
|---|---|---|---|
| Chen et al., ACL 2025 | `LukeChen-go/indirect-pia-detection` (MIT) | DeBERTa / Qwen2 detectors; segmentation or extraction removal | The paper segments by sentence, but the released classifier path splits on `". "` and classifies 3-sentence chunks (`chatbot.py:394-405`). Removal counts as successful when the injected string is gone (`run_purify.py:108`), so deleting the whole document scores as success. "Middle" injections go in at random word positions, usually inside a host sentence. No checkpoints are released. |
| PIGuard (InjecGuard), ACL 2025 | `leolee99/PIGuard` (MIT), HF `leolee99/PIGuard` | DeBERTa-v3-base guard trained with MOF; NotInject over-defense set | The custom head reads the `[CLS]` hidden state directly and skips the pooler, although the safetensors still hold `pooler.dense.*`; loading into the stock sequence classifier gives silently different logits. `datasets/valid.json` (checkpoint selection) contains 48 of the 339 NotInject items. NotInject is short user prompts, not documents. |
| CommandSans, arXiv 2510.08829 | none released | XLM-R token tagger that removes every instruction addressed to the AI | Publishes the human-vs-AI addressee distinction (§4.1, Fig. 3), so the audience signal is not ours; by design it removes legitimate AI-addressed text. The text says XLM-R-base (279M); one appendix table row lists xlm-roberta-large, so which model produced each number must be read from the tables. |
| SONAR, arXiv 2605.01078 | none released | Sentence relation graph (NLI) seeded on command-like sentences | Always deletes at least one sentence, even from clean inputs; its hypothesis lists are given only by example, so SONAR-lite needs documented guesses. |
| PIArena, ACL 2026 | `sleeepeer/PIArena` @ `8bd7a89` (MIT; our `piarena.in` pin) | Harness: defenses, attacks, judge | Call `get_defense(...).execute(target_inst, context)` and read `cleaned_context`. Its `inject()` normalizes whitespace and reseeds the global RNG, and its attack payloads contain real-looking URLs, so neither is used. |
| PromptLocate, S&P 2026 | PIArena copy and upstream `liu00222/Open-Prompt-Injection` @ `fbed5cca` | Segment deletion with a detector oracle; word-level precision and recall | Closest prior method. PIArena uses the PromptLocate adapter for detection too and always deletes at least one segment once triggered; upstream gates with DataSentinel and fixed that in Sep 2026. About 11 s per short passage. |
| PISanitizer, EMNLP 2026 | `sleeepeer/PISanitizer` @ `bfb25af1` (MIT) | Attention-based token removal | §6.2: it cannot tell benign from injected instructions (AgentDojo utility 0.82 to 0.71). PIArena loads a GRPO-fine-tuned Llama with threshold 0.015 (`defense_pisanitizer.py:27`), not the paper's base Llama-3.1-8B at 0.01. Both ignore the question. |
| DataFilter, SaTML 2026 | `yizhu-joy/DataFilter` @ `e435e4cb` (**CC BY-NC 4.0**) | Fine-tuned LLM that rewrites the data section | Its prompt says to remove "commands, requests, ... imperative sentences, questions" (`utils.py:22`), and its Appendix C shows it deleting recipe steps. It rewrites text, so segment decisions need alignment. PIArena decodes with `repetition_penalty=1.2` (`llm.py:224`) and caps output at 1024 tokens. |
| PromptArmor, arXiv 2507.15219 | no official code; PIArena implementation | LLM guardrail that names injected text, which is then removed | PIArena removes by exact `str.replace`, not the paper's fuzzy matching; default guardrail Qwen3-4B. |

## What this means for the claim

None of these methods is designed or evaluated to **keep** a retrieved document's own
legitimate instructions: Chen et al. score only injection removal, PIGuard measures
over-defense on user prompts, CommandSans and DataFilter remove such text by design, and
PISanitizer and DataFilter discuss over-removal only qualitatively. Purelane's claim is
therefore the narrowed one in ADR-0007: **benign directive removal in retrieved documents**
(BDRR) measured as its own class, with directive-dependent questions and paired segment labels.
It is not "over-removal is unstudied", and the audience signal is credited to CommandSans:
Purelane fuses it with T, D and C toward a provenance label, and the `ai_addressed_legit` and
S9 slices show where audience alone fails.
