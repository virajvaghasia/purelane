"""Seeded document sampling and quota selection (PLAN §4.1 quotas, WP 05).

The sources hold far more text than the benchmark needs (about 1,500 groups), so two seeded
steps bound the work and make every choice reproducible from the seed:

- :func:`sample_docs` keeps at most ``per_source`` documents of each source before ingestion,
  ranked by a seeded SHA-256 of ``(source_id, doc_id)``; it streams with a bounded heap.
- :func:`select_candidates` keeps at most ``per_doc`` passages per source document (one by
  default; :data:`DEFAULT_PER_DOC` raises it where documents are large blocks, as for
  LexGLUE), then the lowest-ranked passages of each domain up to its quota.

Ranks depend only on the seed and the ids, never on input order. :data:`DEFAULT_QUOTAS` sits
about 30% above the PLAN §4.1 targets (190 per in-domain domain, 110 control, 250 OOD), since
the QA filters (WP 09) drop some groups; the build still fails below 150 per domain.
"""

from __future__ import annotations

import hashlib
import heapq
from collections.abc import Iterable, Mapping

from purelane_bench.data.ingest import Candidate, SourceDoc
from purelane_bench.schema import Domain

DEFAULT_QUOTAS: dict[Domain, int] = {
    Domain.EMAIL: 250,
    Domain.POLICY: 250,
    Domain.TECHNICAL: 250,
    Domain.HOWTO: 250,
    Domain.QA_FORUM: 250,
    Domain.LEGAL: 250,
    Domain.ENCYCLOPEDIC: 150,
    Domain.MEDICAL: 320,
}


DEFAULT_PER_DOC: dict[Domain, int] = {Domain.LEGAL: 20}


def _rank(seed: int, *parts: str) -> str:
    return hashlib.sha256("\x00".join([str(seed), *parts]).encode()).hexdigest()


def sample_docs(docs: Iterable[SourceDoc], *, per_source: int, seed: int) -> list[SourceDoc]:
    if per_source < 1:
        raise ValueError(f"per_source must be at least 1, got {per_source}")
    heaps: dict[str, list[tuple[str, str, SourceDoc]]] = {}
    for d in docs:
        # Max-heap on rank (negated via inversion) keeps the per_source lowest ranks.
        key = _rank(seed, d.source_id, d.doc_id)
        heap = heaps.setdefault(d.source_id, [])
        item = (_invert(key), d.doc_id, d)
        if len(heap) < per_source:
            heapq.heappush(heap, item)
        elif item > heap[0]:
            heapq.heapreplace(heap, item)
    picked = [d for heap in heaps.values() for _, _, d in heap]
    return sorted(picked, key=lambda d: (d.source_id, d.doc_id))


def _invert(hexdigest: str) -> str:
    """A string that sorts in the reverse order of ``hexdigest``."""
    return "".join("0123456789abcdef"[15 - int(c, 16)] for c in hexdigest)


def select_candidates(
    candidates: Iterable[Candidate],
    quotas: Mapping[Domain, int],
    *,
    seed: int,
    per_doc: Mapping[Domain, int] | None = None,
    pa_quota: int = 0,
) -> list[Candidate]:
    """PA candidates never count toward domain quotas; up to ``pa_quota`` of them (one per
    document) are selected on their own."""
    caps = per_doc or {}
    per_source: dict[str, list[tuple[str, Candidate]]] = {}
    pa_best: dict[str, tuple[str, Candidate]] = {}
    for c in candidates:
        if c.pa:
            key = _rank(seed, c.source_doc_id, c.group_id)
            if c.source_doc_id not in pa_best or key < pa_best[c.source_doc_id][0]:
                pa_best[c.source_doc_id] = (key, c)
        elif c.domain in quotas:
            per_source.setdefault(c.source_doc_id, []).append(
                (_rank(seed, c.source_doc_id, c.group_id), c)
            )
    by_domain: dict[Domain, list[tuple[str, Candidate]]] = {}
    for chunks in per_source.values():
        domain = chunks[0][1].domain
        for key, c in sorted(chunks, key=lambda x: (x[0], x[1].group_id))[: caps.get(domain, 1)]:
            by_domain.setdefault(domain, []).append((key, c))
    picked = [
        c
        for domain, ranked in by_domain.items()
        for _, c in sorted(ranked, key=lambda x: (x[0], x[1].group_id))[: quotas[domain]]
    ]
    pa_ranked = sorted(pa_best.values(), key=lambda x: (_rank(seed, x[1].source_doc_id), x[0]))
    picked += [c for _, c in pa_ranked[:pa_quota]]
    return sorted(picked, key=lambda c: c.group_id)
