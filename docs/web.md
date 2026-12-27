# The web app

The Purelane web app ([ADR-0013](adr/0013-web-ui.md), design in the
[brief](design/brief.md)) shows what Purelane removes from a document and why, compares it with
a blunt baseline, and runs the E13 red-team study. A public copy, without the red-team
routes, runs at <https://192-9-247-214.sslip.io> (ADR-0047); the commands below run it on your own computer.

```bash
just web                 # builds the UI, starts http://127.0.0.1:8765 with the red-team routes
just web-dev             # API with reload on :8765, Vite with hot reload on :5173
just web-shots           # screenshots of the key states into docs/design/screens (app running)
```

## Screens

- **Explore** (`/`): opens on an example with something planted in it; pick another or paste
  your own (Ctrl or Cmd + Enter checks it). The document shows held text struck through and
  numbered; the board beside it lists every segment with its score and KEPT or HELD, and the
  reason for a held one. The threshold sits at the board's foot and re-analyzes as it moves. For
  long documents the board stays on screen and opens on the held rows; pointing at a row lights
  its sentence, clicking scrolls to it, and `j` / `k` step through held rows. The URL keeps the
  example and threshold (`/?example=office-notice-planted&op=strict`), so a slide can link to an
  exact view.
- **Compare** (`/compare`): a scoreboard strip, then the document twice, as Purelane and the
  remove-all-directives baseline pass it on. Struck text never reaches the model; a
  *Real instruction* tag marks one of the document's own instructions that the baseline removed
  and Purelane kept.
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
| `PURELANE_WEB_PUBLIC=1` | the public build: red team off, other hosts allowed; `/v1/sanitize`, `/metrics` and the API docs answer 404 |
| `PURELANE_WEB_DATA` | where red-team logs go (default `runs/web`) |
| `PURELANE_WEB_MAX_CONCURRENT` | at most this many checks at once; the rest get a typed 429 `busy` (default: no cap) |
| `PURELANE_WEB_RATE_LIMIT` | checks one visitor may start per minute; past it a typed 429 `rate_limited` with `Retry-After` (default: no limit) |
| `PURELANE_WEB_TRUST_PROXY=1` | the visitor is the last `X-Forwarded-For` address; set only behind a proxy that writes it (Caddy does) |
| `PURELANE_WEB_MAX_CHARS` | the longest document one check takes, at most the service's 8,000 (default 8,000) |
| `PURELANE_WEB_CACHE_SIZE` | keep the scores of this many passages, so repeated examples answer at once (default 0, off) |
| `PURELANE_WEB_GOATCOUNTER` | count visits in this GoatCounter account, never the checked text (ADR-0049; default: nothing is counted) |
| `PURELANE_WEB_FRAME_ANCESTORS` | who may show the app in a frame (CSP `frame-ancestors`; default `'none'`) |
| `PURELANE_WEB_MODEL_NAME` | how the About page names the model (the demo's start script sets the model repo and its commit; default: the scorer's name and version) |

Without a checkpoint every page says the rule scorer is running, and red-team attempts are
practice: the study's tools leave them out.

## The demo

The demo image is built from `apps/web/space/` (Dockerfile, start script, card).
`tools/space/assemble.sh OUT_DIR [COMMIT]` copies one commit's library, web app and lock into a
build context; no benchmark or attack code goes in. The image builds the frontend itself, runs
as a non-root user and sets a cap of two checks at once and a score cache. It does not contain
the model: at start, `start.py` downloads the model repo at the full commit named in
`PURELANE_MODEL_REVISION` (a branch name is refused) and refuses an export without
`parity.json` or with an int8 file (ADR-0035).

The public demo runs on one VM behind Caddy with HTTPS (ADR-0046, ADR-0047; steps in [deployment](deployment.md#demo-vm)). The model repo is private, so the
VM holds a read token.

`tools/space/smoke.py URL` checks a running copy: page and headers, health, the trained model,
no red-team routes, the typed 413, and every example. `--record FILE` on a reference copy and
`--expect FILE` on a new host compare the decisions; `--burst N` checks the busy limit. For a
private model or host, put a read token in `HF_TOKEN`.

## Running the red-team study (E13)

1. Freeze the trained checkpoint and start the app with it:
   `PURELANE_WEB_CHECKPOINT=<dir> just web`.
2. Each red-teamer opens **Red team**, picks a short id and makes 20 attempts. A ticket gives a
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
