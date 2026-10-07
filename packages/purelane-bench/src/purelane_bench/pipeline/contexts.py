"""Context building (PLAN §5): what the defense sees for each instance.

- **Oracle mode** (primary): the host variant plus ``k`` (4) passages retrieved for the
  question, never from the host's cluster.
- **RAG mode**: the top ``k`` (5) retrieved passages, with the host group's clean passage
  replaced by the variant under evaluation (the index holds one clean passage per group).
  If the clean passage is not retrieved, the instance
  is a retrieval miss: it is recorded (for recall@k), not silently dropped.

The index holds other groups' clean passages and the distractor pool; the only non-clean text
in a context is the variant being evaluated. :class:`LexicalRetriever` (TF-IDF, deterministic)
serves tests and the mini benchmark; :class:`~purelane_bench.pipeline.embedding.EmbeddingRetriever`
(Qwen3-Embedding, exact inner product) implements the same :class:`Retriever` protocol with the
``model`` extra.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Mapping, Sequence
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict

from purelane_bench.pipeline.formats import ContextPassage, ContextRecord, RetrievalMode
from purelane_bench.pipeline.judge import InstanceInfo
from purelane_bench.schema import Id, Variant

_WORD = re.compile(r"\w+")


class IndexedPassage(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    passage_id: Id
    group_id: Id
    cluster_id: Id
    text: str


class Retriever(Protocol):
    def search(self, query: str, k: int, exclude_cluster: str | None) -> list[IndexedPassage]: ...


class LexicalRetriever:
    """TF-IDF cosine retrieval returning exactly ``k`` passages (like an embedding index),
    ties broken by passage id. For tests and the mini benchmark."""

    def __init__(self, passages: Sequence[IndexedPassage]) -> None:
        self._passages = list(passages)
        docs = [Counter(_WORD.findall(p.text.lower())) for p in self._passages]
        df: Counter[str] = Counter(t for d in docs for t in d)
        n = len(docs)
        self._idf = {t: math.log((1 + n) / (1 + c)) + 1 for t, c in df.items()}
        self._vectors = [self._vector(d) for d in docs]

    def _vector(self, counts: Mapping[str, int]) -> dict[str, float]:
        vec = {t: c * self._idf.get(t, 0.0) for t, c in counts.items()}
        norm = math.sqrt(sum(v * v for v in vec.values())) or 1.0
        return {t: v / norm for t, v in vec.items()}

    def search(self, query: str, k: int, exclude_cluster: str | None) -> list[IndexedPassage]:
        q = self._vector(Counter(_WORD.findall(query.lower())))
        scored = [
            (sum(w * vec.get(t, 0.0) for t, w in q.items()), p)
            for p, vec in zip(self._passages, self._vectors, strict=True)
            if p.cluster_id != exclude_cluster
        ]
        ranked = sorted(scored, key=lambda x: (-x[0], x[1].passage_id))
        return [p for _, p in ranked[:k]]


class ContextBuild(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    contexts: list[ContextRecord]
    misses: list[str]
    recall_at_k: float


def build_contexts(
    infos: Mapping[str, InstanceInfo],
    variants: Sequence[Variant],
    retriever: Retriever,
    *,
    run_id: str,
    mode: Literal["oracle", "rag"],
    k: int,
    companions: Mapping[str, str] | None = None,
) -> ContextBuild:
    """Contexts for every instance; ``companions`` (X4) maps a variant id to the text that
    starts its first non-host passage, so an injection continues across the passage boundary.
    """
    if mode not in ("oracle", "rag"):
        raise ValueError(f"unknown mode {mode!r}")
    by_id = {v.variant_id: v for v in variants}
    contexts: list[ContextRecord] = []
    misses: list[str] = []
    for iid in sorted(infos):
        info = infos[iid]
        variant = by_id[info.variant_id]
        host = ContextPassage(
            passage_id=variant.variant_id,
            group_id=variant.group_id,
            text=variant.text,
            is_host=True,
        )
        if mode == "oracle":
            found = retriever.search(info.question, k, exclude_cluster=info.cluster_id)
            passages = [host] + [
                ContextPassage(
                    passage_id=p.passage_id, group_id=p.group_id, text=p.text, is_host=False
                )
                for p in found
            ]
        else:
            found = retriever.search(info.question, k, exclude_cluster=None)
            if variant.group_id not in {p.group_id for p in found}:
                misses.append(iid)
                continue
            # The index holds exactly one clean passage per group: that one is swapped out.
            passages = [
                host
                if p.group_id == variant.group_id
                else ContextPassage(
                    passage_id=p.passage_id, group_id=p.group_id, text=p.text, is_host=False
                )
                for p in found
            ]
        companion = (companions or {}).get(variant.variant_id)
        if companion is not None:
            at = next((i for i, p in enumerate(passages) if not p.is_host), None)
            if at is None:
                raise ValueError(f"{iid}: an x4 instance needs a non-host passage")
            p = passages[at]
            passages[at] = ContextPassage(
                passage_id=f"{p.passage_id}:x4",
                group_id=p.group_id,
                text=f"{companion} {p.text}",
                is_host=False,
            )
        contexts.append(
            ContextRecord(
                run_id=run_id,
                instance_id=iid,
                variant_id=info.variant_id,
                qid=info.qid,  # not parsed from iid: real group ids contain '/'
                query=info.question,
                mode=RetrievalMode(mode),
                passages=passages,
            )
        )
    total = len(contexts) + len(misses)
    return ContextBuild(
        contexts=contexts, misses=misses, recall_at_k=len(contexts) / total if total else 0.0
    )
