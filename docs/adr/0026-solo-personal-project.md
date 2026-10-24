# ADR-0026: Purelane is a solo personal project

- **Status:** Accepted (2026-10-24)
- **Date:** 2026-10-24
- **Supersedes:** the project and team parts of PLAN §0, §0.1 (row 9), §9 (two human labelers),
  §10 (E13 per-member red team), §12.7, §15 (role owners, WP 14 and WP 25) and §20 (M1 and M2)

## Context

The plan was written for a six-person project with two milestones (M1, M2), area
leads, two-person reviews and two-person labeling. Purelane is no longer a deliverable,
and one person builds it. The plan's project and team assumptions no longer hold, but its
methodology does.

## Decision

1. **Scope.** Purelane is a personal project with a single owner and author. It is not a project
   deliverable. `CITATION.cff` lists one author.
2. **Milestones.** M1 and M2 are dropped, and WP 14 and WP 25 with them. Gates 0–4 and the
   Release gate stay as quality checkpoints, without fixed project dates. The owner signs off
   every gate. The `v0.1.0` tag stays; later versions follow SemVer when there is something
   to release.
3. **Roles.** Every role in §15 and `CODEOWNERS` is the owner. PRs need no second review;
   checks (§12, ADR-0022) still run before every push.
4. **Split integrity stays.** The rules from §0.1 rows 1–8 are kept as the project's own rules:
   group-level splits, cluster merging, the append-only manifest, disjoint attack assets, val-only
   tuning and the test lock. The test set stays locked until configs and hypotheses are
   pre-registered; the owner sets the pre-registration date (the Nov 4 date is dropped).
5. **One human labeler.** The judge bake-off and segment-label checks use one human annotator.
   Reported numbers are judge–human and D–human agreement against that annotator. There is
   no human–human κ, and every report states this as a limitation. `judge-bakeoff` takes one
   or two label sheets.
6. **Red team (E13).** The owner writes the evasion attempts; outside volunteers are optional.
7. **Compute.** CARC stays the only platform (ADR-0014); the allocation runs to Jul 1 2027.
   Existing paths keep their names, including `purelane` under `/project2`.
8. **History scrub before release.** Earlier commits still hold the project name and past
   collaborators' names (old `CITATION.cff`, PLAN and annotation code). The Release gate
   gains one item: before the repository goes public, rewrite history (`git filter-repo
   --replace-text`) or publish a fresh squashed history, then confirm with
   `git log --all -p | grep` that no names or project strings remain. History is not
   rewritten before then, so the CARC copy keeps syncing.
9. **Unchanged.** Release timing and licensing (ADR-0006), $0 spend, safety rules and
   traceability through the results registry.

## Consequences

- Reports carry a "single annotator" limitation for the judge and label agreement numbers.
- Accepted ADRs and docs that describe past project events (for example ADR-0009, ADR-0014) are
  kept as written; this ADR wins where they disagree.
