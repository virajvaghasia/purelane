# purelane-web

The Purelane web app (ADR-0013): paste a document and see what Purelane removes and why, compare
it with a baseline, and run the E13 red-team study. Local only until the January 2027 release.

```bash
uv run purelane-web                # http://127.0.0.1:8765
uv run purelane-web openapi        # the API schema, for the frontend's generated types
```

Settings come from the environment: `PURELANE_WEB_SCORER` (`rule` or `onnx`),
`PURELANE_WEB_CHECKPOINT` (the ONNX directory), `PURELANE_WEB_REDTEAM=1`,
`PURELANE_WEB_PUBLIC=1` (red team off) and `PURELANE_WEB_DATA` (logs; default `runs/web`).
Without a checkpoint the app runs the rule scorer and says so on every page.
