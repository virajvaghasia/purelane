"""Which loader reads which source in ``data/manifests/sources.json``."""

from __future__ import annotations

import json
from pathlib import Path

from purelane_bench.data.sources import (
    Loader,
    SourceInfo,
    enron,
    markdown_repo,
    openfda,
    python_docs,
    stackexchange,
    wikibooks,
)
from purelane_bench.data.sources.hf_parquet import (
    load_github_readmes,
    load_lexglue_unfair_tos,
    load_natural_questions,
    load_wikipedia,
)
from purelane_bench.schema import Domain

LOADERS: dict[str, Loader] = {
    "enron": enron.load,
    "gitlab_handbook": markdown_repo.load,
    "gsa_tts_handbook": markdown_repo.load,
    "github_readmes": load_github_readmes,
    "python_docs": python_docs.load,
    "wikibooks": wikibooks.load,
    "stackexchange": stackexchange.load,
    "lexglue_unfair_tos": load_lexglue_unfair_tos,
    "openfda_drug_labels": openfda.load,
    "nq": load_natural_questions,
    "wikipedia": load_wikipedia,
}


def source_info(manifest: Path, source_id: str) -> SourceInfo:
    """The manifest entry for ``source_id`` as a :class:`SourceInfo`."""
    sources = json.loads(manifest.read_text(encoding="utf-8"))["sources"]
    for s in sources:
        if s["source_id"] == source_id:
            return SourceInfo(source_id=source_id, domain=Domain(s["domain"]), license=s["license"])
    raise KeyError(f"{source_id} is not in {manifest}")
