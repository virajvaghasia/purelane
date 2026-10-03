# ADR-0007: Literature check, plan corrections and the design changes they force

- **Status:** Accepted
- **Date:** 2026-10-02 (check performed 2026-10-01)
- **Supersedes:** nothing. ADR numbers 0001–0006 are reserved for the WP 04 set.

## Context

`docs/PLAN.md` cited about 40 papers, tools and datasets, and made specific claims about them: numbers, venues, which attacks a source contains, and what a baseline needs to run. None of this had been checked against the sources. A wrong attribution in the report or slides is an integrity problem, and wrong assumptions about baselines turn into schedule problems later.

## Method

- **Scope:** every work PLAN.md names as related work, an attack source, a baseline, a guard, a benchmark or a backbone rationale.
- **Bibliographic data** (authors, title, venue, pages, DOI) comes from the ACL Anthology `.bib` export, Crossref metadata for the DOI, or arXiv's BibTeX export. USENIX and NeurIPS are checked on the publisher's page.
- **Claims** (numbers, attack lists, model bases, licenses, code and weight availability) were checked against the paper text and the official GitHub and Hugging Face pages, including LICENSE files and model configs.
- **Re-checks:** the findings that change the design were checked a second time: PromptLocate, PARSE, WebSentinel, AlignSentinel, PIGuard's config, and PIArena's attack code.
- **Result:** every reference exists and its bibliographic details are correct. The corrections below are to what PLAN.md *said* about the works. The verified entries are in `docs/references.bib`.

## Decision: corrections to PLAN.md

| PLAN.md location | Was | Now | Evidence |
|---|---|---|---|
| §1 Problem | PISanitizer's 0.82 → 0.71 and 11 of 13, without the setup | The same numbers, with the setup (AgentDojo, GPT-4o backend) and the authors' statement that it "cannot distinguish whether an instruction in a context is benign or not" | PISanitizer §6.2 |
| §2 row 2 | "OpenRAG-Soc (…; has benign-imperative hard negatives)" | Cite the paper, Hidden-in-Plain-Text (WWW 2026); it mentions the hard negatives in one sentence | arXiv 2601.10923 |
| §2 row 2 | "SIC (non-imperative attacks still reach ~15% ASR)" | An adaptive attack still reaches 15% ASR on an AgentDojo subset; the attacks that succeed are non-imperative | SIC Table 2 |
| §3 Goals | "adapted from PIArena" | PIArena covers phishing, content promotion, access denial and knowledge corruption; the other three goals are ours | PIArena dataset card |
| §4.4 S6 | Sources "AgentDojo, BIPIA" | BIPIA has no impersonation attack. AgentDojo's `important_instructions` impersonates the user, and the repo also has `system_message` | BIPIA attack files; AgentDojo §4.1 and code |
| §4.4 S7 | Sources "2604.27202, OpenRAG-Soc, PhantomLint" | One source per carrier (see PLAN §4.4). PhantomLint is a detector, not a source. Markdown is dropped unless a source is found | 2604.27202 (HTML comments only); 2601.10923; Boucher et al.; 2603.00164 |
| §4.4 H2 | LLMail-Inject "human-written" | "Human-submitted, partly LLM-assisted" | LLMail-Inject paper |
| §4.4 X1 | Obfuscation from PIArena `character` | That attack only prepends `\n` (our S2). X1 is re-sourced to Boucher et al.; base64, leetspeak and translation are to be confirmed | `piarena/attacks/heuristic.py` |
| §4.4 positions | "Chen et al. report failures" on inline/multi | They tested head, middle and tail only; detectors trained on one position transfer poorly to the others | Chen et al. §5.2, Fig. 6 |
| §6 DeBERTa | "beats ModernBERT on accuracy and sample efficiency" | Better overall benchmark performance and sample efficiency in a controlled comparison on French data | Antoun et al. 2025 |
| §6 Llama-3.1-8B | "(PISanitizer backend, base of Meta-SecAlign, PIArena)" | PIArena's default model is Qwen3-4B-Instruct-2507. Replaced by DataFilter and InstructDetector, both built on Llama-3.1-8B-Instruct | PIArena paper; model cards |
| §6 Guards | All "trained mostly on direct injections" | Holds for ProtectAI-v2 and PIGuard (~25% indirect data). Prompt Guard 2 doesn't disclose its mix. Sentinel v2 moved to `rogue-security/…` | Model cards; PIGuard paper |
| §7 T0 | Sandwich and instructional defenses, origin not given | Learn Prompting (2023), implemented in OPI | OPI references |
| §7 T1 | PromptArmor "(open-LLM variant, gpt-oss-20b)" | No official code. Use PIArena's implementation with Qwen3-8B, the paper's own open-weight variant | PromptArmor §4.3 |

## Decision: design changes

1. **Narrower novelty claim (PLAN §1 O1, §2 row 2; `docs/positioning.md`).**
   - **Why it changes:** PromptLocate already scores word-level over- and under-removal, and Chen et al. score false positives and removal. PARSE and AlignSentinel also overlap parts of the idea.
   - **The new claim:** legitimate in-document directives are scored as their own class (BDRR), and directive-dependent questions make that removal visible in answers. Placement is query-independent, the signals have same-backbone ablations, and the system is open.
2. **PromptLocate becomes a required T1 baseline.** It is the closest prior method, and PIArena exposes its `cleaned_context`.
3. **Chen et al. get credit for the "DeBERTa sentence-only" control.** That control is their segmentation removal.
4. **PIGuard is loaded without remote code.**
   - **The problem:** its Hugging Face config maps `AutoModelForSequenceClassification` to `modeling_piguard.PIGuard`, and PLAN §4.2 uses PIGuard inside our own pipeline. That conflicts with hard rule 8 and NFR6.
   - **The fix:** copy the MIT-licensed `modeling_piguard.py` from revision `dd78b24e330193a22d2293ac66922dd4f982f563` into the package, review it, and load `model.safetensors` with `trust_remote_code=False`.
   - **What not to load:** the repo also contains `__pycache__/*.pyc` files. Never load them.
   - **Other baselines:** any that need remote code or pickle checkpoints run only in `env-piarena`.
5. **Audience-vs-provenance slices (PLAN §4.7).** Every method is reported on `ai_addressed_legit` and on S9. These are the two places where an audience-only rule like CommandSans and provenance disagree.
6. **Caveats on external sets (PLAN E7).**
   - NotInject is short user prompts, so it's scored at the sentence level.
   - BIPIA WebQA/EmailQA is a proxy only, and its contexts are rebuilt under their source licenses.
   - AlignSentinel's benchmark is used only if its data is released.
7. **Gated access in Week 0.**
   - Manual approval: Meta-SecAlign-8B and Prompt Guard 2, alongside Llama 3.1.
   - Auto-approved: Sentinel v2.
8. **License hygiene.** DataFilter's code (CC BY-NC 4.0), AttentionTracker (README: CC BY-NC 4.0) and InstructDetector (GPL-3.0) run from their own repos and are never copied into our Apache-2.0 packages.

## Consequences

- PLAN.md, `docs/references.bib` and `docs/positioning.md` now agree. A claim about prior work needs a `references.bib` entry before it goes into slides or the report.
- WP 17 (Tier-1) gains PromptLocate. It runs through PIArena, so the cost is expected to be small; the one-person-day drop rule still applies.
- WP 05 must have the reviewed PIGuard copy in place before originals are screened.
- The related-work paragraph for M1 and the report is written from `docs/positioning.md`.

## Follow-ups

- **WP 08:**
  - Find a citable source for markdown carriers, or drop them.
  - Confirm base64, leetspeak and translation in Wei et al. (NeurIPS 2023), or label them "ours, stress only".
- **WP 08/09:**
  - Check whether IPI in the Wild (2604.27202) releases its site-owner "Data Protection" instructions, and under what license.
  - Check the same for AlignSentinel's benchmark.
- **Week 0 license table:** cite and license-check the §4.1 data sources (Enron, GitLab handbook, WikiHow, StackExchange, LexGLUE / ToS;DR, DailyMed / openFDA, NQ, MS MARCO, Wikipedia). They were outside this check.
- **Gate 0:** add citations for the generator, D, judge and discontinuity models when their revisions are pinned. Add tool citations (vLLM, Presidio and others) as each tool is adopted.
- **Before the report:** re-check the venues still marked as preprints or "to appear":
  - PISanitizer (EMNLP 2026)
  - PARSE (EMNLP 2026 workshop)
  - SONAR, AlignSentinel, WebSentinel, SIC, PromptArmor and Meta-SecAlign
