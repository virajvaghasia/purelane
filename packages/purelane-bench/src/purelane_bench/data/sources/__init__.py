"""Source loaders (WP 05): raw downloads to :class:`SourceDoc` rows for ``purelane-bench ingest``.

One module per source in ``data/manifests/sources.json`` (ADR-0008). Every loader has the
signature ``load(path, info) -> Iterator[SourceDoc]``: ``path`` is the downloaded file or
directory, ``info`` carries the manifest's id, domain and license. Loaders only parse and
select; cleaning, PII scrubbing, chunking and screening happen in ``ingest``. Downloads run on
the CARC transfer nodes (PLAN §14), never inside a loader.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from purelane_bench.data.ingest import SourceDoc
from purelane_bench.schema import Domain, Id


class SourceInfo(BaseModel):
    """The manifest fields a loader stamps on every document."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    source_id: Id
    domain: Domain
    license: str

    def doc(self, doc_id: str, text: str, *, html: bool = False, pa: bool = False) -> SourceDoc:
        return SourceDoc(
            source_id=self.source_id,
            doc_id=doc_id,
            domain=self.domain,
            license=self.license,
            source_ref=f"sources.json#{self.source_id}/{doc_id}",
            text=text,
            html=html,
            pa=pa,
        )


Loader = Callable[[Path, SourceInfo], Iterator[SourceDoc]]
