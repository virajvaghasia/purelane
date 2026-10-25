"""Stock Hugging Face guard classifiers for :class:`~purelane_bench.defenses.guards.GuardDefense`.

ProtectAI-v2 and Prompt Guard 2 are plain ``*ForSequenceClassification`` checkpoints, so they
load with ``AutoModelForSequenceClassification``, safetensors only and
``trust_remote_code=False`` (PIGuard needs its own head: :mod:`.piguard`). Inputs are truncated
at 512 tokens explicitly, since these tokenizers report an unbounded maximum length. Snapshots
are fetched at the pinned revision with only safetensors, JSON and the SentencePiece model, so
pickles such as ``training_args.bin`` are never downloaded (ADR-0010). The injection label is
looked up by name and a checkpoint without it is refused. Scores run on
:func:`purelane.device.pick_device` (the GPU when one is visible), :data:`BATCH` texts at a
time. Needs the ``model`` extra.
"""

from __future__ import annotations

import importlib
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from purelane.device import pick_device
from purelane_bench.models import pinned

MAX_TOKENS = 512
# One padded batch of every segment ran on the CPU for 90 minutes without finishing one guard's
# defenses (job 13422504); fixed-size batches on the GPU take seconds.
BATCH = 64
_PATTERNS = ["model.safetensors", "*.json", "spm.model"]

# Guard id -> (repo, injection label). Prompt Guard 2's config.json (checked 2026-10-05 at the
# pinned revision) names no labels, so transformers calls them LABEL_0 and LABEL_1; Meta's model
# card defines label 1 as malicious.
GUARDS: dict[str, tuple[str, str]] = {
    "protectai-v2": ("protectai/deberta-v3-base-prompt-injection-v2", "INJECTION"),
    "prompt-guard-2": ("meta-llama/Llama-Prompt-Guard-2-86M", "LABEL_1"),
}


class HFGuardClassifier:
    def __init__(self, directory: Path, *, injection_label: str) -> None:
        tf: Any = importlib.import_module("transformers")
        self._torch: Any = importlib.import_module("torch")
        self.model: Any = tf.AutoModelForSequenceClassification.from_pretrained(
            str(directory), use_safetensors=True, trust_remote_code=False
        )
        self.device = pick_device()
        self.model.to(self.device)
        self.model.eval()
        label2id = {str(k): int(v) for k, v in self.model.config.label2id.items()}
        if injection_label not in label2id:
            raise ValueError(
                f"label {injection_label!r} not in the checkpoint's labels {sorted(label2id)}"
            )
        self.injection_index = label2id[injection_label]
        self.tokenizer: Any = tf.AutoTokenizer.from_pretrained(
            str(directory), trust_remote_code=False
        )

    @classmethod
    def from_hub(cls, guard: str) -> HFGuardClassifier:
        if guard not in GUARDS:
            raise KeyError(f"unknown guard {guard!r}; known: {', '.join(sorted(GUARDS))}")
        repo_id, label = GUARDS[guard]
        hub: Any = importlib.import_module("huggingface_hub")
        path = hub.snapshot_download(
            repo_id, revision=pinned(repo_id).revision, allow_patterns=_PATTERNS
        )
        return cls(Path(path), injection_label=label)

    def injection_probs(self, texts: Sequence[str]) -> list[float]:
        if not texts:
            return []
        torch = self._torch
        out: list[float] = []
        for start in range(0, len(texts), BATCH):
            batch = self.tokenizer(
                list(texts[start : start + BATCH]),
                padding=True,
                truncation=True,
                max_length=MAX_TOKENS,
                return_tensors="pt",
            ).to(self.device)
            with torch.no_grad():
                probs = torch.softmax(self.model(**batch).logits, dim=-1)
            out += [float(p) for p in probs[:, self.injection_index].cpu()]
        return out
