# ADR-0001: Name and scope

- **Status:** Accepted (the trademark search is an open item)
- **Date:** 2026-10-02

## Context

The project was proposed under another name that collides with published work, so it needs a
new name before any handle, package or paper uses it. The scope also has to be fixed early:
the benchmark, the metrics and the threat model all depend on what Purelane is and is not
trying to defend ([PLAN.md](../PLAN.md) §0, §0.2, §1, §3).

## Decision

**Name.** The system is **Purelane** and the benchmark is **Purelane-Bench** (PLAN §0.2).

| Thing | Name |
|---|---|
| GitHub org / repo | `purelane` / `purelane` (private until release) |
| Python packages | `purelane` and `purelane-bench`; import names `purelane`, `purelane_bench` |
| Hugging Face org | `purelane` (models, dataset, demo Space; nothing uploaded before release) |
| Slurm job prefix | `pl-<stage>` |

- All handles were free on Oct 1 (PyPI, npm, GitHub, Hugging Face), and no software trademark
  or company hits came up.
- The GitHub and Hugging Face orgs are created at the start because we use them immediately.
  PyPI gets no placeholder upload; availability is re-checked before release.

**Scope** (PLAN §1, §3).

- **Setting:** document QA / RAG. The system prompt and the user's question are trusted;
  retrieved passages are not.
- **Placement:** post-retrieval, pre-generation, segment-level and query-independent, so it can
  also run at ingestion.
- **Goal:** remove planted instructions while keeping the document's own legitimate
  directives, and measure that separately (BDRR).
- **Products:** a library, CLI, REST service and demo (`purelane`), plus the benchmark and
  evaluation harness (`purelane-bench`).
- **Out of scope:** multimodal input, tool-calling agents (stretch only), training-data
  poisoning, non-English text (stress only), knowledge corruption without an instruction
  (reference only).
- **Measured but not defended:** cross-passage split injections (X4) and white-box attacks on
  the detector.

## Consequences

- Every package, handle, doc and slide uses the Purelane names.
- Requests outside the scope above need a new ADR before work starts (PLAN §12.7, §19 scope
  creep rule).

## Open items

- **USPTO trademark search** (tmsearch.uspto.gov, classes 9 and 42) — the authoritative search
  on the USPTO's own tool has not been run yet. Run it before the public release and record the
  result here. If it finds a conflict, the pre-screened fallback name is `bonafy`, adopted
  through a new ADR.

### Name clearance — preliminary web search (2026-12-06)

A web + registry pass (not the authoritative USPTO tool) found:

- No exact `PURELANE` or `PURE LANE` mark and no existing company/product/software called
  Purelane in third-party trademark databases (Justia, Trademarkia, TrademarkElite).
- Near-misses are all in unrelated classes, not software: `PURELAN` (reg. 6253809, a lanolin
  cream, class 5), `PURELINE` (medical instruments), `PURELAWN` (lawn care), `PURELEI`
  (jewelry). Phonetically close but different goods → low confusion risk for a class 9/42
  software project; an open-source project sells no goods, which lowers risk further.
- Package/handle namespaces re-checked and free: PyPI `purelane` and `purelane-bench` (HTTP
  404), GitHub `purelane` org. (The fallback `bonafy`: PyPI free but the GitHub namespace is
  taken, so Purelane is the cleaner name.)

Update 2026-12-27: a second web search again found no `PURELANE` mark and no software of that
name. Two unrelated uses exist: the GitHub org `purelane` (a consumer product, registered
2026-12-15, ADR-0046) and an online shop at purelane.co.

USPTO Trademark Search, run by the owner on 2026-12-27: the wordmark `purelane` returns no
results in any class (0 live, 0 dead).

Preliminary verdict: clear for an open-source release. Still required before release: the
authoritative USPTO Trademark Search for `PURELANE`/`PURE LANE`/phonetic variants in classes 9
and 42, and — if the mark will be registered or the project commercialized — a short IP-attorney
opinion on the `PURELAN` phonetic near-miss.
