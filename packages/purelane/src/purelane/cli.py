"""``purelane sanitize FILE`` and ``purelane serve`` (FR6).

Sanitize a text file or JSONL of passages and print JSON, or run the REST service.
A ``.jsonl`` file holds one ``{"text": ...}`` object per line; any other file is one passage.
Until the trained checkpoint exists (WP 16) the scorer is the rule scorer.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path

from purelane import __version__
from purelane.sanitize import DEFAULT_OPERATING_POINT, OPERATING_POINTS, RuleScorer, Sanitizer


def _passages(path: Path) -> list[str]:
    text = path.read_text(encoding="utf-8")
    if path.suffix == ".jsonl":
        return [str(json.loads(line)["text"]) for line in text.splitlines() if line.strip()]
    return [text]


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="purelane", description="Purelane sanitizer")
    parser.add_argument("--version", action="version", version=f"purelane {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)
    san = commands.add_parser("sanitize", help="sanitize passages and print JSON results")
    san.add_argument(
        "file", type=Path, help="a text file, or JSONL with one {'text': ...} per line"
    )
    san.add_argument(
        "--operating-point", choices=sorted(OPERATING_POINTS), default=DEFAULT_OPERATING_POINT
    )
    san.add_argument("--threshold", type=float, help="custom threshold in [0, 1]")
    san.add_argument("--action", choices=["remove", "mask", "flag"], default="remove")
    srv = commands.add_parser("serve", help="run the REST service (needs the serve extra)")
    srv.add_argument("--host", default="127.0.0.1")
    srv.add_argument("--port", type=int, default=8000)
    args = parser.parse_args(argv)
    if args.command == "serve":
        from purelane.server import serve

        serve(args.host, args.port)
        return 0
    path: Path = args.file
    sanitizer = Sanitizer(
        RuleScorer(),
        operating_point=args.operating_point,
        threshold=args.threshold,
        action=args.action,
        mode="fast",
    )
    results = sanitizer.sanitize(_passages(path))
    json.dump(
        [r.model_dump(mode="json") for r in results], sys.stdout, ensure_ascii=False, indent=2
    )
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
