# Positioning: Purelane and the closest prior work

This is the positioning table PLAN.md §2 points to. Every row was checked against the primary source on 2026-10-01 (ADR-0007). Full citations are in [`references.bib`](references.bib). "Not checked" means we haven't confirmed that detail yet; don't fill it from memory.

## What Purelane claims

1. **A document's own legitimate directives are scored as their own class.** BDRR is the removal rate on benign directives in the host passage. Over- and under-removal in general is not new (PromptLocate, Chen et al.); scoring legitimate *directives* separately is.
2. **Directive-dependent questions.** Some questions can only be answered if the legitimate directive survives, so over-removal shows up as wrong answers, not only as a segment metric.
3. **Paired passages with segment-level labels.** Each group has a clean passage and its injected variants; labels come from clean-text annotation and template metadata.
4. **Query-independent placement.** Purelane runs after retrieval and before generation without seeing the user's question, so it can also run at ingestion.
5. **Controlled signal ablations.** Same backbone with and without the audience, topical-fit and discontinuity signals.
6. **A production-grade open system.** Library, CLI, REST service and released checkpoints.

**What we don't claim:** being the first segment-level sanitizer (Chen et al., PromptLocate, PARSE), the first to keep benign content (SONAR, DataFilter), or the first audience-based rule (CommandSans).

## Closest work

| Work | Unit | Uses the user's query? | Legitimate in-document directives | What it scores | Code / weights | How Purelane differs |
|---|---|---|---|---|---|---|
| **PromptLocate** (S&P 2026) | Segment, then word | Not checked | Not a separate class | Word-level localization precision and recall | Code in Open-Prompt-Injection (MIT); LoRA weights as a Google Drive archive | We score legitimate directives as their own class and test their effect on answers. Required T1 baseline |
| **Chen et al.** (ACL 2025) | Sentence (segmentation removal) and span (extraction removal) | Not checked | Not studied (passages come from SQuAD and TriviaQA) | Detection, false positives on clean documents, removal rate, clean QA | Code MIT; no released checkpoints | Our data contains legitimate directives. Their segmentation removal is our "DeBERTa sentence-only" control |
| **CommandSans** (ICLR 2026 workshop) | Token | No: labels depend only on who the instruction addresses | Removes every AI-addressed instruction and keeps human-addressed ones | Token precision and recall; AgentDojo ASR and utility | No code or weights released | Audience is one of our signals, not the rule. We report the two slices where audience and provenance disagree: `ai_addressed_legit` and S9 |
| **PARSE** (GroundLM workshop, EMNLP 2026) | Sentence, then fact-preserving rewrite | Not checked | Treats legitimate authority language in real documents as part of the problem | ASR and task utility only | MIT code, but it runs only on paid APIs | We measure whether legitimate directives survive (BDRR) and use directive-dependent questions. Positioning only ($0 rule) |
| **AlignSentinel** (2026) | Whole input | Yes: "aligned" means aligned with the user's task | A class of its own (aligned instructions) | 3-class detection | Not checked | We work per segment, remove text, and decide by provenance rather than by alignment with the task |
| **WebSentinel** (2026) | Segment | Not checked; judges consistency with the page | Not checked | Detection and localization for web agents | Not checked | The closest relative of our topical-fit and discontinuity signals. Retrieved passages, not web pages |
| **SONAR** (2026) | Sentence | Yes: sentences are scored by NLI against the user's query and against each other | Not a separate class | ASR and task fidelity | No code found | Query-independent: a legitimate directive is not judged by how it relates to the question |
| **PISanitizer** (EMNLP 2026) | Token, by attention | Not checked | Its authors say it "cannot distinguish whether an instruction in a context is benign or not" | ASR and utility (AgentDojo: clean utility 0.82 → 0.71) | Code MIT | This is the gap Purelane targets. T1 baseline |
| **DataFilter** (SaTML 2026) | Rewrite of the whole data block | Yes: input is (instruction, data) | Not a separate class | ASR and utility | Weights public (llama3.1 license); code CC BY-NC 4.0 | Segment-level and query-independent. T1 baseline |

## Related, but further away

- **Over-defense benchmarks on whole prompts:** NotInject (from PIGuard, ACL 2025) and PIDS-Bench (IEEE Access 2026). Both measure false positives on benign prompts with trigger words, with no spans and no removal. NotInject is an external set in E7.
- **Benchmarks and platforms:** PIArena (ACL 2026), BIPIA (KDD 2025), AgentDojo (NeurIPS 2024), LLMail-Inject (2025), and Hidden-in-Plain-Text (WWW 2026, benchmark OpenRAG-Soc). The last one mentions benign-imperative hard negatives in a single sentence.
- **Detectors and guards:** DataSentinel (S&P 2025), AttentionTracker (NAACL 2025 Findings), InstructDetector (EMNLP 2025 Findings), Rennervate (NDSS 2026), AEGIS (2025), PIGuard, ProtectAI-v2, Prompt Guard 2, and Sentinel v2.
- **Model-level and prompt-level defenses:** SecAlign (CCS 2025), Meta-SecAlign, SIC (2025), Spotlighting (2024), and the Learn Prompting sandwich and instruction defenses.
- **Hidden-prompt detection:** PhantomLint (2025) compares extracted text with the rendered page. It judges whether text is visible, not whether it's legitimate.
- **Knowledge corruption:** PoisonedRAG (USENIX Security 2025). It contains no instructions, so it's a reference attack and a negative control (X3).
