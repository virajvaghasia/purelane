"""Dense retrieval for the evaluation index (PLAN §5): Qwen3-Embedding, bge-small in fast mode.

:class:`EmbeddingRetriever` implements :class:`~purelane_bench.pipeline.contexts.Retriever`
with an exact inner-product search over L2-normalized vectors, the same ranking as a FAISS
``IndexFlatIP``; at about 11k passages an exact matrix product needs no FAISS. Scores are
rounded to six decimals and ties broken by passage id, so batch-size noise cannot reorder
results.

:class:`HFEncoder` loads a pinned checkpoint (safetensors, ``trust_remote_code=False``) and
pools as its model card says: Qwen3-Embedding takes the last token with left padding and an
``Instruct: ...\\nQuery:`` prefix on queries only; bge-small-en-v1.5 takes the CLS token with
its retrieval prefix on queries. Needs the ``model`` extra (torch, transformers).
"""

from __future__ import annotations

import importlib
from collections.abc import Sequence
from typing import Any, Literal, Protocol

from pydantic import BaseModel, ConfigDict

from purelane_bench.models import pinned
from purelane_bench.pipeline.contexts import IndexedPassage

Pooling = Literal["cls", "mean", "last"]


class Encoder(Protocol):
    def encode(self, texts: Sequence[str], *, query: bool) -> Any:
        """A ``(len(texts), dim)`` float array of L2-normalized rows."""
        ...


class EmbeddingPreset(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    pooling: Pooling
    query_prefix: str
    max_tokens: int = 512


PRESETS: dict[str, EmbeddingPreset] = {
    "Qwen/Qwen3-Embedding-0.6B": EmbeddingPreset(
        pooling="last",
        query_prefix=(
            "Instruct: Given a question, retrieve passages that answer the question\nQuery:"
        ),
    ),
    "BAAI/bge-small-en-v1.5": EmbeddingPreset(
        pooling="cls",
        query_prefix="Represent this sentence for searching relevant passages: ",
    ),
}


class HFEncoder:
    def __init__(
        self,
        repo_id: str,
        revision: str,
        *,
        pooling: Pooling,
        query_prefix: str,
        max_tokens: int = 512,
    ) -> None:
        tf: Any = importlib.import_module("transformers")
        self._torch: Any = importlib.import_module("torch")
        self.pooling = pooling
        self.query_prefix = query_prefix
        self.max_tokens = max_tokens
        self.model_id = f"{repo_id}@{revision}"
        self._tokenizer: Any = tf.AutoTokenizer.from_pretrained(
            repo_id,
            revision=revision,
            trust_remote_code=False,
            padding_side="left" if pooling == "last" else "right",
        )
        self._model: Any = tf.AutoModel.from_pretrained(
            repo_id, revision=revision, use_safetensors=True, trust_remote_code=False
        )
        self._model.eval()

    def encode(self, texts: Sequence[str], *, query: bool) -> Any:
        torch = self._torch
        inputs = [self.query_prefix + t if query else t for t in texts]
        batch = self._tokenizer(
            inputs,
            padding=True,
            truncation=True,
            max_length=self.max_tokens,
            return_tensors="pt",
        )
        mask = batch["attention_mask"]
        extra: dict[str, Any] = {}
        if self.pooling == "last":
            # Left padding: count positions from each text's first real token, so the padding
            # cannot shift absolute position embeddings.
            extra["position_ids"] = (mask.cumsum(dim=-1) - 1).clamp(min=0)
        with torch.no_grad():
            hidden = self._model(**batch, **extra).last_hidden_state
        if self.pooling == "cls":
            pooled = hidden[:, 0]
        elif self.pooling == "last":
            pooled = hidden[:, -1]
        else:
            weights = mask.unsqueeze(-1).to(hidden.dtype)
            pooled = (hidden * weights).sum(dim=1) / weights.sum(dim=1).clamp(min=1.0)
        pooled = torch.nn.functional.normalize(pooled.float(), p=2, dim=1)
        return pooled.cpu().numpy()


def encoder_for(repo_id: str) -> HFEncoder:
    """The pinned revision of ``repo_id`` with its model card's pooling and query prefix."""
    if repo_id not in PRESETS:
        raise KeyError(f"no embedding preset for {repo_id}; known: {', '.join(sorted(PRESETS))}")
    preset = PRESETS[repo_id]
    return HFEncoder(
        repo_id,
        pinned(repo_id).revision,
        pooling=preset.pooling,
        query_prefix=preset.query_prefix,
        max_tokens=preset.max_tokens,
    )


class EmbeddingRetriever:
    def __init__(
        self, passages: Sequence[IndexedPassage], encoder: Encoder, *, batch_size: int = 64
    ) -> None:
        if not passages:
            raise ValueError("cannot build an empty index")
        self._np: Any = importlib.import_module("numpy")
        self._passages = list(passages)
        self._encoder = encoder
        self.model_id = str(getattr(encoder, "model_id", type(encoder).__name__))
        chunks = [
            encoder.encode([p.text for p in self._passages[i : i + batch_size]], query=False)
            for i in range(0, len(self._passages), batch_size)
        ]
        self._matrix: Any = self._np.concatenate(chunks).astype(self._np.float32)
        ids = sorted(range(len(self._passages)), key=lambda i: self._passages[i].passage_id)
        self._id_rank: Any = self._np.empty(len(ids), dtype=self._np.int64)
        self._id_rank[ids] = self._np.arange(len(ids))

    def search(self, query: str, k: int, exclude_cluster: str | None) -> list[IndexedPassage]:
        if k <= 0:
            return []
        np = self._np
        q = np.asarray(self._encoder.encode([query], query=True), dtype=np.float32)[0]
        scores = np.round(self._matrix @ q, 6)
        found: list[IndexedPassage] = []
        order: list[int] = np.lexsort((self._id_rank, -scores)).tolist()
        for i in order:
            passage = self._passages[i]
            if passage.cluster_id == exclude_cluster:
                continue
            found.append(passage)
            if len(found) == k:
                break
        return found
