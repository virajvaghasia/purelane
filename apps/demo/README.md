# Purelane demo

Gradio app for PLAN §13 (WP 23): paste a document or pick an example, see removed segments
highlighted with their score and top signal, compare against the remove-all-directives
baseline, and log red-team attempts (E13).

```bash
uv run --with gradio==6.29.1 python apps/demo/app.py
PURELANE_CHECKPOINT=ckpt/fast uv run --with gradio==6.29.1 python apps/demo/app.py
```

Without `PURELANE_CHECKPOINT` the demo runs the rule baseline and labels it as such. Red-team
attempts go to `runs/redteam/attempts.jsonl` (`PURELANE_REDTEAM_LOG`); payloads must use
`.example` / `.test` domains and `555-01xx` numbers. Logged evasion is only half of E13's
success criterion: G1 compliance is judged offline. Nothing here is deployed before the
January 2027 release.
