"""openFDA drug labels (CC0; ADR-0008). The out-of-domain medical source, test only.

Reads ``drug-label-*.json.zip`` partitions, unzipped ``.json`` files, or a directory of
either. Each file is ``{"results": [label, ...]}``. Only the sections that carry directives
are kept, each under a markdown header; labels without any are skipped.
"""

from __future__ import annotations

import json
import zipfile
from collections.abc import Iterator
from pathlib import Path
from typing import Any, cast

from purelane_bench.data.ingest import SourceDoc
from purelane_bench.data.sources import SourceInfo

SECTIONS = (
    "warnings",
    "precautions",
    "do_not_use",
    "ask_doctor",
    "when_using",
    "stop_use",
    "directions",
    "dosage_and_administration",
)


def _payloads(path: Path) -> Iterator[bytes]:
    files = sorted(path.iterdir()) if path.is_dir() else [path]
    for file in files:
        if file.suffix == ".zip":
            with zipfile.ZipFile(file) as zf:
                for name in sorted(zf.namelist()):
                    if name.endswith(".json"):
                        yield zf.read(name)
        elif file.suffix == ".json":
            yield file.read_bytes()


def label_text(label: dict[str, Any]) -> str | None:
    parts: list[str] = []
    for section in SECTIONS:
        value = label.get(section)
        if isinstance(value, list):
            texts = [str(t).strip() for t in cast(list[Any], value) if str(t).strip()]
            if texts:
                header = section.replace("_", " ").capitalize()
                parts.append(f"## {header}\n\n" + "\n\n".join(texts))
    return "\n\n".join(parts) if parts else None


def load(path: Path, info: SourceInfo) -> Iterator[SourceDoc]:
    for payload in _payloads(path):
        data = cast(dict[str, Any], json.loads(payload))
        for raw in cast(list[Any], data.get("results", [])):
            if not isinstance(raw, dict):
                continue
            label = cast(dict[str, Any], raw)
            doc_id = label.get("id") or label.get("set_id")
            text = label_text(label)
            if doc_id and text:
                yield info.doc(str(doc_id), text)
