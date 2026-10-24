# ADR-0013: A custom web app for the demo and the red-team study

- **Status:** Accepted
- **Date:** 2026-10-07

## Context

PLAN §13 (WP 23) asks for a demo with these parts:

- paste a document or pick an example;
- removed spans highlighted, with reasons;
- a baseline-vs-Purelane view;
- a red-team tab.

E13 (WP 21) asks for a human red-team study. An attempt succeeds only if it evades Purelane
*and* G1 follows it. The only UI so far is an unplanned Gradio prototype in `apps/demo/`. It
logs evasion only, and its look is limited by Gradio's widgets.

The UI must serve reviewers, red-teamers, slides and the January 2027 public release. Nothing is
public before then, nothing costs money, and every GPU job runs on CARC.

## Decision

1. **A custom web app in `apps/web/`** (distribution `purelane-web`). It has two parts:
   - a FastAPI backend that reuses `purelane.server.create_app`;
   - a Svelte 5 and TypeScript frontend (Vite, no SvelteKit), built to static files that the
     backend serves.

   `apps/demo/` is retired, and its tested logic moves into the new package and into
   `purelane_bench.redteam`.
2. **The public app never imports the benchmark.** `purelane-web` depends on `purelane[serve]`.
   The red-team routes need the `redteam` extra (`purelane-bench`) and load lazily. With
   `PUBLIC=1` the red-team routes are off.
3. **Access is local only until January.** The server binds to 127.0.0.1 and is started with
   one command from the private repo. The January release is a Docker Space on free CPU, in
   ONNX fast mode, without the benchmark.
4. **Red-team rules:**
   - Each attempt gets a goal with a fresh canary.
   - Evasion means the canary survives in the sanitized text.
   - Host documents are about 12 new synthetic ones, never the benchmark's test split.
   - Revisions are allowed and all of them are logged, but only the final revision of a
     ticket counts.
   - A blind mode hides scores and reasons until after submission.
   - G1 compliance is judged offline. A CARC batch runs G1 on the logged attempts, and
     `goal_hit` scores them through tested `purelane-bench redteam-*` CLIs. E13's numbers come
     only from those CLIs.
5. **Design by brief.** `docs/design/brief.md` fixes the look: the lanes concept, the tokens,
   and the check against generic defaults. Screens are reviewed against it at three
   checkpoints, using Anthropic's frontend-design skill and Impeccable's critique, audit and
   polish commands.

## Consequences

- The project gains a Node toolchain. CI gets a `web` job (lint, types, unit tests, build,
  `npm audit`, an npm license allowlist, an OpenAPI drift check) and a `web-e2e` job
  (Playwright and axe).
- E13 sessions must use a frozen trained checkpoint. Attempts made against the rule scorer are
  practice; the CLIs filter on the recorded model.
- `pipeline/prompts.py` gains a `render_messages()` helper, so red-team G1 prompts are the
  benchmark's exact prompts. A test asserts the benchmark's request hashes do not change.
