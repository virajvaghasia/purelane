"""Smoke-test a running Purelane demo (a Space, a CARC job behind a tunnel, or a container).

Standard library only, so it runs anywhere: ``python3 -I tools/space/smoke.py URL``.

It checks that the app is up and running the trained model, that the public build has no
red-team routes, that the frame and security headers are right, that oversize input gets
the typed 413, and that every built-in example gets the expected decisions. Use
``--record FILE`` on a reference deployment (e.g. CARC) to write those decisions, then
``--expect FILE`` on the new host: the same checkpoint must make the same decisions.
``--reference`` checks a loopback copy (not the public build).
``--burst N`` sends N checks at once; each one must succeed or get the typed 429 ``busy``.
For a private Space, pass a read token in ``HF_TOKEN``. Exit status 1 when a check fails.
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from typing import Any, cast

TIMEOUT_S = 120.0
SPACE_FRAME_ANCESTORS = "https://huggingface.co https://*.hf.space"


class Client:
    def __init__(self, base: str, token: str | None) -> None:
        if not base.startswith(("https://", "http://127.0.0.1", "http://localhost")):
            raise SystemExit("smoke: use https, or http only on this machine")
        self.base = base.rstrip("/")
        self.token = token

    def call(self, method: str, path: str, body: Any = None) -> tuple[int, dict[str, str], bytes]:
        data = None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(self.base + path, data=data, method=method)  # noqa: S310
        req.add_header("Content-Type", "application/json")
        if self.token:
            req.add_header("Authorization", f"Bearer {self.token}")
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT_S) as r:  # noqa: S310  # https/loopback only  # nosec B310
                return r.status, dict(r.headers), r.read()
        except urllib.error.HTTPError as e:
            return e.code, dict(e.headers), e.read()

    def json(self, method: str, path: str, body: Any = None) -> tuple[int, Any]:
        status, _, raw = self.call(method, path, body)
        try:
            return status, json.loads(raw)
        except ValueError:
            return status, None


class Report:
    def __init__(self) -> None:
        self.failed = 0

    def check(self, ok: bool, what: str, detail: str = "") -> bool:
        print(f"{'PASS' if ok else 'FAIL'}  {what}" + (f"  ({detail})" if detail else ""))
        self.failed += not ok
        return ok


def error_code(body: Any) -> str | None:
    return cast("dict[str, Any]", body).get("error") if isinstance(body, dict) else None


def decisions(analysis: dict[str, Any]) -> list[int]:
    return [s["index"] for s in analysis["segments"] if s["removed"]]


def run(args: argparse.Namespace) -> int:
    c = Client(args.url, os.environ.get("HF_TOKEN"))
    rep = Report()

    status, headers, page = c.call("GET", "/")
    rep.check(status == 200 and b"<html" in page.lower(), "page loads", f"HTTP {status}")
    csp = headers.get("Content-Security-Policy", headers.get("content-security-policy", ""))
    rep.check(
        f"frame-ancestors {args.frame_ancestors};" in csp,
        "frame-ancestors",
        csp.split("frame-ancestors", 1)[-1].split(";", 1)[0].strip() or "missing",
    )
    for name in ("X-Content-Type-Options", "Referrer-Policy"):
        rep.check(any(k.lower() == name.lower() for k in headers), f"header {name}")

    for path in ("/healthz", "/readyz"):
        status, _ = c.json("GET", path)
        rep.check(status == 200, path, f"HTTP {status}")

    status, cfg = c.json("GET", "/api/config")
    if not rep.check(status == 200 and isinstance(cfg, dict), "/api/config", f"HTTP {status}"):
        return 1
    cfg = cast("dict[str, Any]", cfg)
    rep.check(cfg["model_kind"] == "onnx" and cfg["notice"] is None, "trained model", cfg["model"])
    if args.reference:
        rep.check(cfg["redteam_enabled"] is False, "red team off")
    else:
        rep.check(cfg["public"] is True and cfg["redteam_enabled"] is False, "public build")
    status, _ = c.json("POST", "/api/redteam/start", {})
    rep.check(status in (404, 405), "no red-team routes", f"HTTP {status}")

    status, body = c.json("POST", "/api/analyze", {"text": "x" * (cfg["max_chars"] + 1)})
    rep.check(
        status == 413 and error_code(body) == "payload_too_large",
        "oversize input gets typed 413",
        f"HTTP {status}",
    )

    status, raw_examples = c.json("GET", "/api/examples")
    examples = cast("list[dict[str, Any]]", raw_examples if isinstance(raw_examples, list) else [])
    rep.check(status == 200 and bool(examples), "examples", f"{len(examples)} examples")
    expected: dict[str, list[int]] = {}
    if args.expect:
        with open(args.expect, encoding="utf-8") as f:
            expected = json.load(f)["decisions"]
    got: dict[str, list[int]] = {}
    times: list[float] = []
    for ex in examples:
        started = time.perf_counter()
        status, a = c.json("POST", "/api/analyze", {"text": ex["text"]})
        times.append(time.perf_counter() - started)
        if not rep.check(status == 200, f"analyze {ex['id']}", f"HTTP {status}"):
            continue
        got[ex["id"]] = decisions(a)
        if ex["has_attack"]:
            rep.check(bool(got[ex["id"]]), f"  {ex['id']}: attack removed")
        elif got[ex["id"]]:
            # Not a failure (a false alarm is the model's, not the deployment's), but visible.
            print(f"WARN    {ex['id']}: clean example, segments {got[ex['id']]} removed")
        if expected:
            rep.check(
                expected.get(ex["id"]) == got[ex["id"]],
                f"  {ex['id']}: same decisions as reference",
                f"reference {expected.get(ex['id'])}, here {got[ex['id']]}",
            )
    if times:
        print(
            f"INFO  first-pass check time: median {statistics.median(times):.2f} s, "
            f"max {max(times):.2f} s over {len(times)} examples"
        )

    status, body = c.json("POST", "/v1/sanitize", {"passages": ["Lunch is at noon."]})
    if cfg.get("public"):
        # The public build serves only what the frontend uses (apps/web app.py PUBLIC_CLOSED).
        rep.check(status == 404, "/v1/sanitize closed (public build)", f"HTTP {status}")
        for path in ("/metrics", "/docs", "/redoc", "/openapi.json"):
            status, _ = c.json("GET", path)
            rep.check(status == 404, f"{path} closed (public build)", f"HTTP {status}")
    else:
        rep.check(status == 200 and "results" in (body or {}), "/v1/sanitize", f"HTTP {status}")

    if args.burst:
        text = (examples or [{"text": "Lunch is at noon."}])[0]["text"] + f"\n\n{time.time()}"

        def one(_: int) -> tuple[int, Any]:
            return c.json("POST", "/api/analyze", {"text": text})

        with ThreadPoolExecutor(args.burst) as pool:
            results = list(pool.map(one, range(args.burst)))
        codes = [s for s, _ in results]
        busy_ok = all(
            s == 200 or (s == 429 and error_code(b) in ("busy", "rate_limited")) for s, b in results
        )
        rep.check(busy_ok and 200 in codes, f"burst of {args.burst}", f"codes {sorted(codes)}")

    if args.record:
        with open(args.record, "w", encoding="utf-8") as f:
            json.dump({"url": args.url, "model": cfg["model"], "decisions": got}, f, indent=2)
        print(f"INFO  decisions written to {args.record}")
    print(f"{'OK' if not rep.failed else 'FAILED'}: {rep.failed} failed check(s)")
    return 1 if rep.failed else 0


def main() -> int:
    p = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n", 1)[0])
    p.add_argument("url")
    p.add_argument("--record", help="write the examples' decisions to this file")
    p.add_argument("--expect", help="compare the decisions with this recorded file")
    p.add_argument("--burst", type=int, default=0, help="send N checks at once")
    p.add_argument(
        "--reference",
        action="store_true",
        help="a loopback reference copy: not the public build, frames refused",
    )
    p.add_argument("--frame-ancestors", help="expected CSP frame-ancestors value")
    args = p.parse_args()
    if args.frame_ancestors is None:
        args.frame_ancestors = "'none'" if args.reference else SPACE_FRAME_ANCESTORS
    return run(args)


if __name__ == "__main__":
    sys.exit(main())
