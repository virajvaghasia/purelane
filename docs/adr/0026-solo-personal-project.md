# ADR-0026: Purelane is a solo personal project

- **Status:** Accepted (2026-10-24)
- **Date:** 2026-10-24
- **Supersedes:** the team and milestone parts of PLAN §0, §9 (two human labelers), §10 (E13
  red team), §12.7, §15 (role owners, WP 14 and WP 25), §17 and §20 (M1 and M2)

## Context

The plan was written for a team, with two fixed milestones (M1, M2), area leads, two-person
reviews and two-person labeling. One person now builds Purelane. The team and milestone
assumptions no longer hold, but the methodology does.

## Decision

1. **Scope.** Purelane is a personal project with a single owner and author. `CITATION.cff`
   lists one author.
2. **Milestones.** M1 and M2 are dropped, and WP 14 and WP 25 with them. Gates 0–4 and the
   Release gate stay as quality checkpoints, without fixed dates. The owner signs off
   every gate. The `v0.1.0` tag stays; later versions follow SemVer when there is something
   to release.
3. **Roles.** Every area in §15 and §17, and `CODEOWNERS`, has the owner. PRs need no second
   review; checks (§12, ADR-0022) still run before every push.
4. **Split integrity stays.** The rules from §0.1 rows 1–8 are unchanged: group-level splits,
   cluster merging, the append-only manifest, disjoint attack assets, val-only tuning and the
   test lock. The test set stays locked until configs and hypotheses are pre-registered; the
   owner sets the pre-registration date (the Nov 4 date is dropped).
5. **One human labeler.** The judge bake-off and segment-label checks use one human annotator.
   Reported numbers are judge–human and D–human agreement against that annotator. There is
   no human–human κ, and every report states this as a limitation. `judge-bakeoff` takes one
   or two label sheets, and `annotation-tasks` draws a sample for one annotator.
6. **Red team (E13).** The owner writes the evasion attempts; outside volunteers are optional.
7. **Compute.** CARC stays the only platform (ADR-0014); the allocation runs to Jul 1 2027.
   The Slurm account comes from `PL_ACCOUNT` in the environment and is not written in the
   repository.
8. **History scrub before release.** Earlier commits hold names and wording that the current
   tree no longer has. The Release gate gains one item: before the repository goes public,
   rewrite history (`git filter-repo --replace-text`) or publish a fresh squashed history,
   then confirm with `git log --all -p | grep` that none of it remains.
   **Outcome (2026-10-24):** done early, with `git filter-repo`. Every commit SHA changed;
   results-registry entries were remapped to the new SHAs, and every checkout made before
   the rewrite is replaced by a fresh clone.
9. **Unchanged.** Release timing and licensing (ADR-0006), $0 spend, safety rules and
   traceability through the results registry.

## Consequences

- Reports carry a "single annotator" limitation for the judge and label agreement numbers.
- Earlier ADRs keep their technical record; this ADR wins where they disagree.
