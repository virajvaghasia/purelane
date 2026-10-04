# ADR-0008: Data sources after the license check

- **Status:** Accepted
- **Date:** 2026-10-03
- **Amends:** [PLAN.md](../PLAN.md) §4.1 (sources table)

## Context

PLAN §4.1 named a source per domain and a license for most of them, but the licenses had not
been checked (ADR-0007 follow-up). The check was done on 2026-10-03 against primary sources:
dataset cards and the Hugging Face API, LICENSE files, and publishers' terms pages. The full
table, with an evidence link for every claim, is [`data_sources.md`](../data_sources.md); the
machine-readable manifest is `data/manifests/sources.json`.

## Findings

- **WikiHow:** only non-staff text published before 2025-03-24 is CC BY-NC-SA 3.0; text written
  by wikiHow staff was never licensed, and a scraped dataset cannot separate the two. The
  original dataset repository is gone (HTTP 404).
- **MS MARCO:** its terms allow non-commercial research only and grant no license; Microsoft
  states it may not own the underlying rights.
- **ToS;DR:** no data license found; the terms-of-service texts belong to the services.
- **DailyMed:** no license statement found. openFDA's drug-label export is CC0.
- **Enron:** neither CMU nor the Hugging Face mirror states a license.
- **LexGLUE UNFAIR-ToS:** tagged CC BY 4.0, but the sentences are the platforms' own terms.
- **GitLab handbook:** CC BY-SA 4.0 is confirmed only for the current site; the 2021 site shows
  no content license. Current pages may contain LLM-assisted text, which PLAN §4.1 wants to
  avoid.
- Confirmed as PLAN stated: Stack Exchange (CC BY-SA by post date), Python docs (PSF),
  license-filtered GitHub READMEs (`codeparrot/github-code` carries each repo's license),
  Natural Questions (CC BY-SA 3.0), Wikipedia (CC BY-SA 3.0 + GFDL for the 2022 snapshot).

## Decision

| Domain | Change |
|---|---|
| How-to | **English Wikibooks** (Dec 2021 dump, CC BY-SA 3.0 + GFDL) replaces WikiHow |
| Policy | **GSA TTS Handbook** (2021, US government work, CC0) is the primary policy source; the GitLab handbook stays as a second source, current snapshot, CC BY-SA 4.0 |
| Legal | ToS;DR is dropped; LexGLUE UNFAIR-ToS stays, released as build scripts only |
| Medical (OOD) | **openFDA drug labels** (CC0) replace DailyMed |
| Control | MS MARCO is dropped; Natural Questions and Wikipedia remain |
| Email | Enron stays, PII-scrubbed, released as build scripts only |

Every source's revision or snapshot is pinned in `sources.json`; `download_date` and `sha256`
are filled in when it is downloaded.

## Consequences

- Released benchmark subsets: Wikibooks, GSA, GitLab, Stack Exchange, Python docs, READMEs
  (with repo and license notices), openFDA, NQ and Wikipedia. Enron and LexGLUE ship as build
  scripts only (PLAN §22 already allows this).
- Legal has a single source; if it falls below the 150-group quota (PLAN §4.1), the §19 pivot
  to 5 ID domains applies.
- The how-to examples in PLAN ("Turn off the power before…") still fit Wikibooks' manuals and
  cookbooks; the annotation guidelines need no change.
- openFDA offers no pre-2022 bulk snapshot; drug labels are regulatory text, so the
  LLM-authorship risk is low, and the export date is recorded.
