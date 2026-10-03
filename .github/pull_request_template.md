## What and why

<!-- What does this change do, and why is it needed? Link the work-package issue. -->

Closes #

## How it was tested

<!-- Commands run, new tests, sample output for data-producing work, results-registry IDs. -->

## Checklist

- [ ] Linked the work-package issue; acceptance criteria are met
- [ ] Tests added or updated; `just check` passes locally
- [ ] Coverage: at least 85% overall and 90% line + branch on any core module touched
- [ ] Docs updated (docstrings, `docs/`, README) where behavior changed
- [ ] `CHANGELOG.md` updated under "Unreleased" for user-visible changes
- [ ] Contract change (schema, `DefenseOutput`, stage formats, split rules, metrics)? ADR added and two approvals requested
- [ ] Every commit is signed off (`git commit -s`) from a GitHub noreply address
- [ ] No AI-tool attribution in commits or in this description
- [ ] Fixtures are synthetic or self-written; payloads use `.example` / `.test` domains and `555-01xx` numbers
- [ ] About 400 changed lines or fewer (or explained above)
