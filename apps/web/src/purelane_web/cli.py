"""``purelane-web``: run the web app on this machine, or print its OpenAPI schema.

Until the public release the app is local only, so it refuses to listen on anything but the
loopback interface unless ``PURELANE_WEB_PUBLIC=1`` (the January Space).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import webbrowser
from collections.abc import Sequence
from dataclasses import replace

from purelane_web.config import WebConfig

LOOPBACK = frozenset({"127.0.0.1", "localhost", "::1"})


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="purelane-web", description=__doc__)
    parser.add_argument("command", nargs="?", choices=["serve", "openapi"], default="serve")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--redteam", action="store_true", help="enable the red-team routes")
    parser.add_argument("--open", action="store_true", help="open the app in a browser")
    args = parser.parse_args(argv)

    from purelane_web.app import build_app

    if args.command == "openapi":
        # With the red-team routes, so the frontend's generated types cover them too.
        app = build_app(WebConfig(redteam=True), static_dir=None)
        print(json.dumps(app.openapi(), indent=2))
        return 0
    try:
        config = WebConfig.from_env(os.environ)
        if args.redteam:
            config = replace(config, redteam=True)
    except ValueError as exc:
        print(f"purelane-web: {exc}", file=sys.stderr)
        return 2
    if args.host not in LOOPBACK and not config.public:
        print(
            "purelane-web: local only until the public release; use --host 127.0.0.1",
            file=sys.stderr,
        )
        return 2
    import uvicorn

    url = f"http://{args.host}:{args.port}"
    if args.open:
        webbrowser.open(url)
    print(f"Purelane web on {url}", file=sys.stderr)
    uvicorn.run(build_app(config), host=args.host, port=args.port, log_level="warning")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
