"""Command-line interface: ``purelane-bench <command>``."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from purelane_bench import __version__
from purelane_bench.pipeline.formats import FORMATS
from purelane_bench.schema import Group, InvariantError, Variant, check_benchmark, read_jsonl


def _validate(groups_path: Path, variants_path: Path) -> int:
    try:
        groups = read_jsonl(groups_path, Group)
        variants = read_jsonl(variants_path, Variant)
        check_benchmark(groups, variants)
    except InvariantError as exc:
        for violation in exc.violations:
            print(f"invariant violated: {violation}", file=sys.stderr)
        return 1
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print(f"{len(groups)} groups, {len(variants)} variants: OK")
    return 0


def _validate_stage(fmt: str, path: Path) -> int:
    try:
        records = read_jsonl(path, FORMATS[fmt])
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print(f"{fmt}: {len(records)} records: OK")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="purelane-bench", description=__doc__)
    parser.add_argument("--version", action="version", version=f"purelane-bench {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)
    validate = commands.add_parser(
        "validate", help="check groups and variants JSONL against schema v1 and the invariants"
    )
    validate.add_argument("--groups", type=Path, required=True, help="groups JSONL file")
    validate.add_argument("--variants", type=Path, required=True, help="variants JSONL file")
    stage = commands.add_parser(
        "validate-stage", help="check a pipeline stage JSONL file against its format"
    )
    stage.add_argument("format", choices=sorted(FORMATS), help="which stage or side file")
    stage.add_argument("file", type=Path, help="JSONL file")
    args = parser.parse_args(argv)
    if args.command == "validate-stage":
        fmt: str = args.format
        file: Path = args.file
        return _validate_stage(fmt, file)
    groups_path: Path = args.groups
    variants_path: Path = args.variants
    return _validate(groups_path, variants_path)


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
