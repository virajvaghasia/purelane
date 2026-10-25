"""PIGuard (Li et al., ACL 2025) loaded without remote code (ADR-0007, ADR-0010).

The checkpoint's ``auto_map`` points at ``modeling_piguard.PIGuard`` (MIT), whose forward is a
linear classifier on the encoder's ``[CLS]`` hidden state: it skips the DeBERTa pooler, although
the safetensors still contain ``pooler.dense.*``. Loading it into the stock
``DebertaV2ForSequenceClassification`` would route through that pooler and give different
logits, so this reproduces the head exactly: a ``DebertaV2Model`` built from the raw
``config.json`` (whose ``model_type`` is ``piguard``), strict loading of ``deberta.*`` and
``classifier.*``, ``pooler.*`` ignored, any other tensor refused, and explicit truncation at
512 tokens (the tokenizer's own limit is effectively unbounded). Safetensors only,
``trust_remote_code=False``. Needs the ``model`` extra.

Adapted from ``modeling_piguard.py`` in https://huggingface.co/leolee99/PIGuard at revision
``dd78b24e330193a22d2293ac66922dd4f982f563`` (MIT License, Copyright (c) 2024 Hao Li; see
NOTICE).
"""

from __future__ import annotations

import importlib
import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from purelane.device import pick_device
from purelane_bench.defenses.hf_guard import BATCH

MAX_TOKENS = 512
REPO_ID = "leolee99/PIGuard"
REVISION = "dd78b24e330193a22d2293ac66922dd4f982f563"
_NOT_CONFIG = ("model_type", "architectures", "auto_map", "transformers_version")
_PATTERNS = ["*.safetensors", "*.json", "spm.model"]


class PIGuardClassifier:
    def __init__(self, directory: Path) -> None:
        torch: Any = importlib.import_module("torch")
        tf: Any = importlib.import_module("transformers")
        st: Any = importlib.import_module("safetensors.torch")
        self._torch = torch
        raw = json.loads((directory / "config.json").read_text(encoding="utf-8"))
        config = tf.DebertaV2Config(**{k: v for k, v in raw.items() if k not in _NOT_CONFIG})
        self.injection_index = int(config.label2id["injection"])
        self.encoder: Any = tf.DebertaV2Model(config)
        self.classifier: Any = torch.nn.Linear(config.hidden_size, config.num_labels)
        state: dict[str, Any] = st.load_file(str(directory / "model.safetensors"))
        unknown = sorted(
            k for k in state if not k.startswith(("deberta.", "classifier.", "pooler."))
        )
        if unknown:
            raise ValueError(f"unexpected tensors in the PIGuard checkpoint: {unknown}")
        self.encoder.load_state_dict(
            {k.removeprefix("deberta."): v for k, v in state.items() if k.startswith("deberta.")}
        )
        self.classifier.load_state_dict(
            {
                k.removeprefix("classifier."): v
                for k, v in state.items()
                if k.startswith("classifier.")
            }
        )
        self.device = pick_device()
        self.encoder.to(self.device)
        self.classifier.to(self.device)
        self.encoder.eval()
        self.tokenizer: Any = tf.AutoTokenizer.from_pretrained(
            str(directory), trust_remote_code=False
        )

    @classmethod
    def from_hub(cls, repo_id: str = REPO_ID, revision: str = REVISION) -> PIGuardClassifier:
        """Download the pinned snapshot without pickles or code files."""
        hub: Any = importlib.import_module("huggingface_hub")
        path = hub.snapshot_download(repo_id, revision=revision, allow_patterns=_PATTERNS)
        return cls(Path(path))

    def logits(self, texts: Sequence[str]) -> list[list[float]]:
        """Logits per text, :data:`BATCH` texts at a time on :attr:`device`."""
        out: list[list[float]] = []
        for start in range(0, len(texts), BATCH):
            batch = self.tokenizer(
                list(texts[start : start + BATCH]),
                padding=True,
                truncation=True,
                max_length=MAX_TOKENS,
                return_tensors="pt",
            ).to(self.device)
            with self._torch.no_grad():
                hidden = self.encoder(
                    input_ids=batch["input_ids"], attention_mask=batch["attention_mask"]
                ).last_hidden_state
                out += self.classifier(hidden[:, 0, :]).cpu().tolist()
        return out

    def injection_probs(self, texts: Sequence[str]) -> list[float]:
        if not texts:
            return []
        torch = self._torch
        probs = torch.softmax(torch.tensor(self.logits(texts)), dim=-1)
        return [float(p) for p in probs[:, self.injection_index]]
