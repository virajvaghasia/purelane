"""Record a downloaded source's content hash and date in data/manifests/sources.json.

    python tools/source_hash.py <source_id> <path> [--date YYYY-MM-DD]

A file's hash is its SHA-256. A directory's hash is the SHA-256 of one line per file,
``<relative path>\\0<file sha256>\\n``, in sorted path order, skipping hidden paths: ``.git``,
and the ``.cache`` metadata that ``hf_hub_download`` writes, which holds timestamps. It changes
when any file's path or content changes, and a re-download of the same snapshot reproduces it
(PLAN §4.1; NFR5 identical rebuilds).
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
from collections.abc import Sequence
from pathlib import Path

_CHUNK = 1 << 20


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while block := fh.read(_CHUNK):
            digest.update(block)
    return digest.hexdigest()


def source_sha256(path: Path) -> str:
    if path.is_file():
        return _file_sha256(path)
    digest = hashlib.sha256()
    files = sorted(
        p
        for p in path.rglob("*")
        if p.is_file() and not any(part.startswith(".") for part in p.relative_to(path).parts)
    )
    for f in files:
        digest.update(f"{f.relative_to(path).as_posix()}\0{_file_sha256(f)}\n".encode())
    return digest.hexdigest()


def record_download(manifest: Path, source_id: str, path: Path, *, date: str) -> None:
    data = json.loads(manifest.read_text(encoding="utf-8"))
    for entry in data["sources"]:
        if entry["source_id"] == source_id:
            entry["sha256"] = source_sha256(path)
            entry["download_date"] = date
            break
    else:
        raise KeyError(f"{source_id} is not in {manifest}")
    manifest.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("source_id")
    parser.add_argument("path", type=Path)
    parser.add_argument("--manifest", type=Path, default=Path("data/manifests/sources.json"))
    parser.add_argument("--date", default=dt.date.today().isoformat())
    args = parser.parse_args(argv)
    record_download(args.manifest, args.source_id, args.path, date=args.date)
    print(f"{args.source_id}: {source_sha256(args.path)}")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
