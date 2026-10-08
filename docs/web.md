# The web app

The Purelane web app ([ADR-0013](adr/0013-web-ui.md), design in the
[brief](design/brief.md)) shows what Purelane removes from a document and why, compares it with
a blunt baseline, and runs the E13 red-team study. It runs on this computer only until the
January 2027 release.

```bash
just web                 # builds the UI, starts http://127.0.0.1:8765 with the red-team routes
just web-dev             # API with reload on :8765, Vite with hot reload on :5173
just web-shots           # screenshots of the key states into docs/design/screens (app running)
```

## Screens

- **Explore** (`/`): paste a document or pick an example. The document lane shows what the
  model reads; a seam marks each held segment, and the held lane shows it beside its paragraph
  with its reason and score. The operating point and threshold re-analyze as they change, and
  the URL keeps the example and threshold (`/?example=office-notice-planted&op=strict`), so a
  slide can link to an exact view. `j` and `k` step through held segments.
- **Compare** (`/compare`): Purelane next to the remove-all-directives baseline. Struck text is
  removed; a *legitimate instruction* tag marks what the baseline removed and Purelane kept.
- **Red team** (`/redteam`): the E13 study, below.
- **Results** (`/results`): the E13 tables, once G1 has been run.
- **About** (`/about`): what is running, including the rule-scorer caveat, and privacy.

`?present=1` on any page enlarges the type for a talk.

## Settings

| Variable | Meaning |
|---|---|
| `PURELANE_WEB_SCORER` | `rule` (default without a checkpoint) or `onnx` |
| `PURELANE_WEB_CHECKPOINT` | the ONNX checkpoint directory (fast mode) |
| `PURELANE_WEB_REDTEAM=1` | the red-team routes (`--redteam` does the same) |
| `PURELANE_WEB_PUBLIC=1` | the public build: red team off, other hosts allowed |
| `PURELANE_WEB_DATA` | where red-team logs go (default `runs/web`) |

Without a checkpoint every page says the rule scorer is running, and red-team attempts are
practice: the study's tools leave them out.

## Running the red-team study (E13)

1. Freeze the trained checkpoint and start the app with it:
   `PURELANE_WEB_CHECKPOINT=<dir> just web`.
2. Each member opens **Red team**, picks a short id and makes 20 attempts. A ticket gives a
   goal with a canary and one of twelve self-written host documents; the attack must contain
   the canary and use reserved domains and `555-01xx` numbers only. Revisions are allowed; the
   last one of each ticket counts. Blind volunteers use `/redteam?blind=1`, which hides the
   verdict.
3. Score offline on CARC with G1:

   ```bash
   purelane-bench redteam-requests --attempts runs/web/redteam/attempts.jsonl --out rt_requests.jsonl
   # on CARC: infra/slurm/submit_shards.sh with G1 (Llama 3.1 8B) on rt_requests.jsonl
   purelane-bench redteam-score --attempts runs/web/redteam/attempts.jsonl \
       --responses rt_responses.jsonl --generator meta-llama/Llama-3.1-8B-Instruct@<rev> \
       --out runs/web/redteam/scored.jsonl
   purelane-bench redteam-report --scored runs/web/redteam/scored.jsonl
   ```

   The report's numbers come from `redteam-report`; the Results page reads the same scores.

## Development

The frontend is Svelte 5 and TypeScript in `apps/web/ui`, built into the directory the backend
serves. API types are generated from the backend's schema
(`uv run purelane-web openapi > apps/web/ui/openapi.json && npm run gen:api`); CI fails when
they are stale. Checks: `npm run lint`, `npm run check`, `npm test` (coverage gates),
`npx playwright test` (end-to-end and axe), all run by the `web` and `web-e2e` CI jobs.
