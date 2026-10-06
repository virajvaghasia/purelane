"""Ingestion (WP 05, PLAN §4.2): source documents to candidate passages for the split.

For each document, in order: extract (HTML) and clean; scrub PII (email domain); chunk into
80-250-word passages on segment boundaries; screen each passage; keep in-domain passages only
if the rule tagger finds at least one directive; then drop exact and near duplicates (word
trigram Jaccard >= 0.8), keeping the first occurrence. Every drop is counted by reason.

PA documents are injection-like on purpose, so the screen records their reasons but never
drops them. The control (encyclopedic) and OOD (medical) domains need no directive.
"""

from __future__ import annotations

import hashlib
import re
from collections import Counter
from collections.abc import Collection, Iterable, Sequence

from pydantic import BaseModel, ConfigDict, Field

from purelane.directives import is_directive
from purelane.screen import screen_text
from purelane.segment import Piece
from purelane_bench.data.chunk import Chunk, chunk_document
from purelane_bench.data.clean import clean_text, html_to_text
from purelane_bench.data.dedup import NEAR_DUP_THRESHOLD, near_duplicate_pairs
from purelane_bench.data.pii import scrub_pii
from purelane_bench.schema import Domain, Id
from purelane_bench.splits import SplitCandidate

ID_DOMAINS = frozenset(
    {Domain.EMAIL, Domain.POLICY, Domain.TECHNICAL, Domain.HOWTO, Domain.QA_FORUM, Domain.LEGAL}
)
PII_DOMAINS = frozenset({Domain.EMAIL})
MIN_GROUPS_PER_DOMAIN = 150
_UNSAFE_ID = re.compile(r"[^A-Za-z0-9_.:/-]")


class QuotaError(ValueError):
    """A domain has too few groups (PLAN §4.1: the build fails below 150)."""


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class SourceDoc(_Model):
    source_id: Id
    doc_id: str = Field(min_length=1)
    domain: Domain
    license: str = Field(min_length=1)
    source_ref: str = Field(min_length=1)
    text: str
    html: bool = False
    pa: bool = False


class Candidate(_Model):
    group_id: Id
    source_doc_id: Id
    chunk_idx: int
    domain: Domain
    license: str
    source_ref: str
    text: str
    pieces: list[Piece]
    pa: bool
    directive_count: int
    screen_reasons: list[str]


class IngestReport(_Model):
    documents: int
    chunks: int
    kept: dict[Domain, int]
    dropped: dict[str, int]
    pii_counts: dict[str, int]


class IngestResult(_Model):
    candidates: list[Candidate]
    report: IngestReport


MAX_DOC_ID = 100  # leaves room for "-<chunk>" within the schema's 128-character ids


def _safe_id(raw: str) -> str:
    """A schema-safe id; long ones keep a prefix plus a hash of the full id, so they stay unique."""
    cleaned = _UNSAFE_ID.sub("_", raw)
    cleaned = cleaned if cleaned[:1].isalnum() else f"x{cleaned}"
    if len(cleaned) <= MAX_DOC_ID:
        return cleaned
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12]
    return f"{cleaned[: MAX_DOC_ID - 13]}-{digest}"


def _normalized(text: str) -> str:
    return " ".join(text.casefold().split())


def _candidate(doc: SourceDoc, chunk: Chunk, directives: int, reasons: list[str]) -> Candidate:
    source_doc_id = _safe_id(f"{doc.source_id}-{doc.doc_id}")
    return Candidate(
        group_id=f"{source_doc_id}-{chunk.chunk_idx}",
        source_doc_id=source_doc_id,
        chunk_idx=chunk.chunk_idx,
        domain=doc.domain,
        license=doc.license,
        source_ref=doc.source_ref,
        text=chunk.text,
        pieces=chunk.pieces,
        pa=doc.pa,
        directive_count=directives,
        screen_reasons=reasons,
    )


def ingest(
    docs: Iterable[SourceDoc],
    *,
    threshold: float = NEAR_DUP_THRESHOLD,
    flagged_only: bool = False,
) -> IngestResult:
    """Candidates from ``docs``. With ``flagged_only`` (the PA pass, PLAN §4.2 step 6) only the
    passages the screen flags are kept, marked ``pa``, without the directive filter; they still
    need a human review before labeling (legitimate text that looks like an attack, or a real
    attack)."""
    dropped: Counter[str] = Counter()
    pii: Counter[str] = Counter()
    staged: list[Candidate] = []
    n_docs = n_chunks = 0
    for doc in docs:
        n_docs += 1
        text = html_to_text(doc.text) if doc.html else clean_text(doc.text)
        if doc.domain in PII_DOMAINS:
            scrubbed = scrub_pii(text)
            text = scrubbed.text
            pii.update(scrubbed.counts)
        for chunk in chunk_document(doc.doc_id, text):
            n_chunks += 1
            screen = screen_text(chunk.text)
            if flagged_only:
                if not screen.flagged:
                    dropped["not_flagged"] += 1
                    continue
                pa_doc = doc.model_copy(update={"pa": True})
                directives = sum(is_directive(seg) for _, seg in chunk.pieces)
                staged.append(_candidate(pa_doc, chunk, directives, screen.reasons))
                continue
            if screen.flagged and not doc.pa:
                dropped.update(f"screen:{r}" for r in screen.reasons[:1])
                continue
            directives = sum(is_directive(seg) for _, seg in chunk.pieces)
            if doc.domain in ID_DOMAINS and not doc.pa and directives == 0:
                dropped["no_directive"] += 1
                continue
            staged.append(_candidate(doc, chunk, directives, screen.reasons))

    seen: set[str] = set()
    unique: list[Candidate] = []
    for c in staged:
        key = _normalized(c.text)
        if key in seen:
            dropped["duplicate_exact"] += 1
            continue
        seen.add(key)
        unique.append(c)

    pairs = near_duplicate_pairs({c.group_id: c.text for c in unique}, threshold)
    partners: dict[str, set[str]] = {}
    for a, b in pairs:
        partners.setdefault(a, set()).add(b)
        partners.setdefault(b, set()).add(a)
    kept_ids: set[str] = set()
    candidates: list[Candidate] = []
    for c in unique:
        if partners.get(c.group_id, set()) & kept_ids:
            dropped["duplicate_near"] += 1
            continue
        kept_ids.add(c.group_id)
        candidates.append(c)

    kept = Counter(c.domain for c in candidates)
    report = IngestReport(
        documents=n_docs,
        chunks=n_chunks,
        kept=dict(kept),
        dropped=dict(dropped),
        pii_counts=dict(pii),
    )
    return IngestResult(candidates=candidates, report=report)


def check_quotas(
    kept: dict[Domain, int],
    *,
    minimum: int = MIN_GROUPS_PER_DOMAIN,
    domains: Collection[Domain] = ID_DOMAINS,
) -> None:
    short = sorted(f"{d}={kept.get(d, 0)}" for d in domains if kept.get(d, 0) < minimum)
    if short:
        raise QuotaError(f"domains below {minimum} groups: {', '.join(short)}")


def to_split_candidates(
    candidates: Sequence[Candidate], *, pilot: Collection[str] = ()
) -> list[SplitCandidate]:
    return [
        SplitCandidate(
            group_id=c.group_id,
            source_doc_id=c.source_doc_id,
            domain=c.domain,
            text=c.text,
            pilot=c.group_id in pilot,
            pa=c.pa,
        )
        for c in candidates
    ]
