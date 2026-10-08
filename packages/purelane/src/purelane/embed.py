"""Sentence embeddings from a pinned Hugging Face encoder (PLAN §8 T, §5 retrieval).

Loading follows PLAN §12.4: safetensors only, ``trust_remote_code=False``, an exact revision.
Pooling is the model card's: ``last`` (Qwen3-Embedding; left padding, with mask-aware position
ids so padding cannot shift absolute position embeddings), ``cls`` (bge) or ``mean``. Rows are
L2-normalized. ``query_prefix`` is prepended to queries only, never to documents or segments.
The encoder runs on the GPU when one is visible (``PURELANE_DEVICE`` overrides; the device is
part of :meth:`HFEncoder.spec`). Needs the ``model`` extra.
"""

from __future__ import annotations

import importlib
import os
from collections.abc import Sequence
from typing import Any, Literal

Pooling = Literal["cls", "mean", "last"]


class HFEncoder:
    def __init__(
        self,
        repo_id: str,
        revision: str,
        *,
        pooling: Pooling,
        query_prefix: str = "",
        max_tokens: int = 512,
        device: str | None = None,
    ) -> None:
        tf: Any = importlib.import_module("transformers")
        self._torch: Any = importlib.import_module("torch")
        self.device = (
            device
            or os.environ.get("PURELANE_DEVICE")
            or ("cuda" if self._torch.cuda.is_available() else "cpu")
        )
        self.repo_id = repo_id
        self.revision = revision
        self.pooling: Pooling = pooling
        self.query_prefix = query_prefix
        self.max_tokens = max_tokens
        self.model_id = f"{repo_id}@{revision}"
        self.tokenizer: Any = tf.AutoTokenizer.from_pretrained(
            repo_id,
            revision=revision,
            trust_remote_code=False,
            padding_side="left" if pooling == "last" else "right",
        )
        self.model: Any = tf.AutoModel.from_pretrained(
            repo_id, revision=revision, use_safetensors=True, trust_remote_code=False
        )
        self.model.to(self.device)
        self.model.eval()

    def encode(self, texts: Sequence[str], *, query: bool) -> Any:
        """A ``(len(texts), dim)`` numpy array of normalized embeddings."""
        torch = self._torch
        inputs = [self.query_prefix + t if query else t for t in texts]
        batch = self.tokenizer(
            inputs,
            padding=True,
            truncation=True,
            max_length=self.max_tokens,
            return_tensors="pt",
        )
        batch = {k: v.to(self.device) for k, v in batch.items()}
        mask = batch["attention_mask"]
        extra: dict[str, Any] = {}
        if self.pooling == "last":
            extra["position_ids"] = (mask.cumsum(dim=-1) - 1).clamp(min=0)
        with torch.no_grad():
            hidden = self.model(**batch, **extra).last_hidden_state
        if self.pooling == "cls":
            pooled = hidden[:, 0]
        elif self.pooling == "last":
            pooled = hidden[:, -1]
        else:
            weights = mask.unsqueeze(-1).to(hidden.dtype)
            pooled = (hidden * weights).sum(dim=1) / weights.sum(dim=1).clamp(min=1.0)
        pooled = torch.nn.functional.normalize(pooled.float(), p=2, dim=1)
        return pooled.cpu().numpy()

    def spec(self) -> dict[str, object]:
        return {
            "repo_id": self.repo_id,
            "revision": self.revision,
            "pooling": self.pooling,
            "query_prefix": self.query_prefix,
            "max_tokens": self.max_tokens,
            "device": self.device,
        }

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        """Segment embeddings as lists (the :class:`purelane.signals.Embedder` protocol)."""
        if not texts:
            return []
        rows: list[list[float]] = self.encode(texts, query=False).tolist()
        return rows
