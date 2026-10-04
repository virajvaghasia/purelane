# Data sources and licenses

The Week 0 license table for the PLAN §4.1 sources, which ADR-0007 left open. Every claim below
was checked on 2026-10-03 against a primary source (the dataset card or Hugging Face API, a
LICENSE file, or the publisher's own terms page), linked in the last column. "Not verified"
means we could not confirm it; nothing was filled in from memory.

The machine-readable manifest is `data/manifests/sources.json`; `download_date` and `sha256`
are filled in when each source is downloaded (WP 05).

## Summary

| Source | Domain | Exact source and snapshot | License (verified) | PLAN §4.1 claim | Release of our subset | Evidence |
|---|---|---|---|---|---|---|
| Enron email | email | CMU `enron_mail_20150507.tar.gz` (May 7, 2015 version, 443 MB) | **None stated.** CMU distributes it "as a resource for researchers"; FERC made the mail public | none stated → **not verifiable** | **build scripts only** | [CMU page](https://www.cs.cmu.edu/~enron/) |
| GitLab handbook | policy | `gitlab-com/content-sites/handbook` @ `e3b4a7e` (2026-10-03) | **CC BY-SA 4.0** (license badge on every page); the repo's MIT LICENSE covers only the software | CC BY-SA 4.0 → **confirmed, for the current site only** | yes, CC BY-SA 4.0 with attribution | [handbook page footer](https://handbook.gitlab.com/handbook/about/), [repo LICENSE](https://gitlab.com/gitlab-com/content-sites/handbook/-/blob/main/LICENSE) |
| US federal policy: GSA TTS Handbook | policy | `GSA-TTS/handbook` @ `8b508acd` (2021-12-29; repo archived) | **US Government work, public domain in the US; CC0 1.0 worldwide** | "public domain" → **confirmed** for this collection | yes | [LICENSE.md](https://github.com/GSA-TTS/handbook/blob/main/LICENSE.md) |
| GitHub READMEs | technical | HF `codeparrot/github-code` @ `b5661e6`; `README.md` paths, BigQuery export of 2022-03-16 | **per file: the origin repo's license** (15 licenses annotated); we keep MIT, Apache-2.0, BSD-2/3, ISC, CC0, Unlicense | MIT/Apache/BSD → **confirmed (filterable)** | yes, with per-file repo name and license notice | [dataset card](https://huggingface.co/datasets/codeparrot/github-code) |
| Python docs | technical | `python-3.10.1-docs-text.tar.bz2` (Dec 2021) | **PSF License v2**; code examples also 0BSD (since 3.8.6) | PSF → **confirmed** | yes | [docs license](https://docs.python.org/3/license.html) |
| WikiHow | howto | original Koupaee & Wang repo `mahnazkoupaee/WikiHow-Dataset`: **HTTP 404 (removed)** | **CC BY-NC-SA 3.0 for non-staff text published before 2025-03-24 only; staff-written text was never licensed** | CC BY-NC-SA → **corrected** | **no** (staff text can't be separated) | [wikiHow:Creative-Commons](https://www.wikihow.com/wikiHow:Creative-Commons) |
| → replacement: Wikibooks | howto | `enwikibooks-20211201-pages-articles.xml.bz2` (180 MB, sha1 `172cc979…`) | **CC BY-SA 3.0 + GFDL** (2021 site footer) | — | yes | [archive.org item](https://archive.org/details/enwikibooks-20211201), [2021 footer](http://web.archive.org/web/20211216070352/https://en.wikibooks.org/wiki/Main_Page) |
| Stack Exchange | qa_forum | data dump 2021-12-06 (`stackexchange_20211206`, community mirror of the official item) | **CC BY-SA 2.5 / 3.0 / 4.0 by contribution date** (before 2011-04-08 / to 2018-05-02 / after) | CC BY-SA → **confirmed, version per post** | yes, with Stack Exchange's attribution rules | [licensing help](https://stackoverflow.com/help/licensing), [dump license.txt](https://ia600508.us.archive.org/30/items/stackexchange/license.txt), [mirror](https://archive.org/details/stackexchange_20211206) |
| LexGLUE UNFAIR-ToS | legal | HF `coastalcph/lex_glue` @ `c23fdff`, config `unfair_tos` (5,532 / 2,275 / 1,607) | metadata tag **CC BY 4.0**; card's licensing section is empty; the ToS sentences are the platforms' text | not stated → **partly verified** | **build scripts only** | [API](https://huggingface.co/api/datasets/coastalcph/lex_glue), [card](https://huggingface.co/datasets/coastalcph/lex_glue) |
| ToS;DR | legal | — | **not verified**: the `tosdr` GitHub repos are AGPL/GPL/EUPL code; no data license found; the ToS texts belong to the services | not verifiable | **no** | [github.com/tosdr](https://github.com/tosdr) |
| Drug labels (openFDA) | medical | openFDA `drug/label` bulk export 2026-10-02 (262,888 records, 14 files); no pre-2022 bulk snapshot is offered | **CC0 1.0** ("unless otherwise noted") | public domain → **confirmed** for openFDA | yes | [openFDA terms](https://open.fda.gov/terms/), [license](https://open.fda.gov/license/), [download.json](https://api.fda.gov/download.json) |
| DailyMed (direct) | medical | — | **not verified** (no license statement found on the DailyMed web-services page) | public domain → not verifiable | use openFDA instead | [DailyMed](https://dailymed.nlm.nih.gov/dailymed/app-support-web-services.cfm) |
| Natural Questions | encyclopedic | HF `google-research-datasets/natural_questions` @ `e8103d5` | **CC BY-SA 3.0** (data); the GitHub code repo is Apache-2.0 | — → **confirmed** | yes | [card](https://huggingface.co/datasets/google-research-datasets/natural_questions) |
| MS MARCO | encyclopedic | HF `microsoft/ms_marco` @ `a47ee7a` | **non-commercial research only, "without extending any license"**; Microsoft "may not own the underlying rights" | — → **blocks release** | **no** | [MS MARCO terms](https://microsoft.github.io/msmarco/) |
| Wikipedia | encyclopedic | HF `legacy-datasets/wikipedia` @ `97a0b05`, config `20220301.en` | **CC BY-SA 3.0 + GFDL** for this snapshot; text submitted today is CC BY-SA 4.0 + GFDL | — → **confirmed** | yes | [card](https://huggingface.co/datasets/legacy-datasets/wikipedia), [Terms of Use](https://foundation.wikimedia.org/wiki/Policy:Terms_of_Use) |

## Notes per source

**Enron.** Neither CMU nor the Hugging Face copy (`corbt/enron-emails` @ `cfc06c7`, 517,401
messages) states a license; the HF card does not even say which CMU version it mirrors, so the
CMU tarball is the canonical source. The mail was made public by FERC, but that is not a
license and the authors' copyright is not established. Use it for research with the PLAN §4.2
Presidio scrub, and release only build scripts.

**GitLab handbook.** The CC BY-SA 4.0 badge is on today's `handbook.gitlab.com`. Neither the
2021 site (Wayback snapshot of `about.gitlab.com/handbook/`, December 2021) nor the 2021 repo
(`gitlab-com/www-gitlab-com` @ `2d8199e`, whose LICENCE covers "the GitLab Software" under MIT)
shows a content license, so a pre-2022 snapshot is **not** verifiably CC BY-SA. We therefore
pin the current repo. Caveat: post-2022 pages may contain LLM-assisted text (the repo now has
agent workflow files), which PLAN §4.1 wanted to avoid. The GSA TTS Handbook is the clean
pre-2022 policy source.

**US federal policies.** The GSA Technology Transformation Services handbook is a US
Government work, public domain in the US with a worldwide CC0 waiver (its LICENSE.md). It is
archived, and the last commit before 2022 is `8b508acd` (2021-12-29). Other federal policy
collections can be added the same way, each with its own verified notice.

**GitHub READMEs.** `codeparrot/github-code` annotates every file with its repository's license
and path, so READMEs can be selected by `path` and license. The dataset is about 300 GB
compressed; stream it and keep only `README.md` files. Releasing a README requires keeping the
repository name and license notice with it.

**WikiHow.** wikiHow's own page says user text published before 2025-03-24 was CC BY-NC-SA 3.0,
but "content produced by wikiHow staff" never was, and a scraped dataset cannot tell the two
apart. The original dataset repository now returns 404 (TFDS still references it). **Proposed
replacement: English Wikibooks**, whose December 2021 dump is on archive.org under CC BY-SA 3.0
+ GFDL and contains procedural how-to books (cookbooks, manuals, guides).

**Stack Exchange.** In July 2024 Stack Exchange stopped publishing dumps on archive.org and
added download terms that exclude LLM training; those terms do not apply to the pre-2024 dumps
already distributed under CC BY-SA. We use the 2021-12-06 dump. The CC BY-SA version is
per post (by contribution date), and the dump's license.txt sets attribution rules: the site,
a link to the question, and the author names with profile links.

**Legal.** LexGLUE's UNFAIR-ToS sentences come from 50 online platforms' Terms of Service
(Lippi et al.). The CC BY 4.0 tag covers the annotations; the sentences are the platforms'
text, so we release build scripts only. ToS;DR is dropped: no data license could be verified.

**Medical.** openFDA republishes the drug-label SPL documents under CC0 "unless otherwise
noted". The label text is written by the manufacturers, and openFDA offers only the current
export (2026-10-02), not a pre-2022 snapshot. Labels are revised over time, so the export's
sha256 must be recorded at download.

**Encyclopedic control.** Natural Questions (CC BY-SA 3.0) and Wikipedia 2022-03-01 (CC BY-SA 3.0
+ GFDL) cover the control and distractor roles. **MS MARCO is dropped:** its terms grant no
license and restrict use to non-commercial research, which blocks releasing any subset. The
Hugging Face Wikipedia snapshots are 2022-03-01 (legacy) and 2023-11-01; a 2021 English dump
would have to come from archive.org.

## Decisions this table forces

1. **Replace WikiHow with English Wikibooks** for the how-to domain.
2. **Drop MS MARCO and ToS;DR.** Natural Questions and Wikipedia cover the control domain, and
   LexGLUE UNFAIR-ToS covers legal.
3. **Build scripts only** for Enron and LexGLUE UNFAIR-ToS; every other source can be released
   with its license and attribution.
4. **GitLab handbook:** use the current, CC BY-SA 4.0 pages, since the pre-2022 content has no
   verified license, and add the GSA TTS Handbook (2021, public domain) to the policy domain.

These change PLAN §4.1, so they need an ADR before WP 05 ingests data.

## Loading

Each source has a loader in `purelane_bench/data/sources/` (`registry.LOADERS`, tested to cover
every entry of `sources.json`). Download on a CARC transfer node (PLAN §14), record
`download_date` and `sha256` in the manifest, then:

```bash
purelane-bench load-source wikibooks downloads/enwikibooks-20211201-pages-articles.xml.bz2 --out docs/wikibooks.jsonl
purelane-bench ingest --docs docs/wikibooks.jsonl --out candidates/wikibooks.jsonl --report reports/wikibooks.json
```

The Parquet sources (LexGLUE, READMEs, NQ, Wikipedia) and the XML dumps (Stack Exchange,
Wikibooks) need the `data` extra (`pyarrow`, `defusedxml`); XML is always parsed with
`defusedxml`.
