"""Per-segment log-probabilities from a base causal LM for the D signal (PLAN §8).

One conditional pass scores the whole passage left to right; every token goes to the segment
its first character falls in, so a separator is scored with the segment after it. One batched
unconditional pass scores each segment (with its separator) alone. Both start from the
tokenizer's BOS token, or EOS when there is none (Qwen3 base). A passage longer than
``max_tokens`` is scored in consecutive windows, each restarting from that token.

Loading follows PLAN §12.4 (safetensors, ``trust_remote_code=False``, pinned revision). The LM
runs on the GPU when one is visible (:func:`purelane.device.pick_device`).
Needs the ``model`` extra.
"""

from __future__ import annotations

import bisect
import importlib
from collections.abc import Sequence
from typing import Any

from purelane.device import pick_device
from purelane.features import SegmentLogprob


class PmiScorer:
    def __init__(
        self,
        repo_id: str,
        revision: str,
        *,
        max_tokens: int = 1024,
        batch_size: int = 16,
        device: str | None = None,
    ) -> None:
        tf: Any = importlib.import_module("transformers")
        self._torch: Any = importlib.import_module("torch")
        self.model_id = f"{repo_id}@{revision}"
        self.repo_id = repo_id
        self.revision = revision
        self.max_tokens = max_tokens
        self.batch_size = batch_size
        self.tokenizer: Any = tf.AutoTokenizer.from_pretrained(
            repo_id, revision=revision, trust_remote_code=False
        )
        self._model: Any = tf.AutoModelForCausalLM.from_pretrained(
            repo_id, revision=revision, use_safetensors=True, trust_remote_code=False
        )
        self.device = pick_device(device)
        self._model.to(self.device)
        self._model.eval()
        bos = self.tokenizer.bos_token_id
        self._start: int = int(bos if bos is not None else self.tokenizer.eos_token_id)

    def spec(self) -> dict[str, object]:
        return {"repo_id": self.repo_id, "revision": self.revision, "max_tokens": self.max_tokens}

    def _logprobs(self, rows: Sequence[Sequence[int]]) -> list[list[float]]:
        """Log-probability of each token of each row, given the start token and the row so far."""
        torch = self._torch
        width = 1 + max(len(r) for r in rows)
        ids = torch.zeros((len(rows), width), dtype=torch.long)
        mask = torch.zeros((len(rows), width), dtype=torch.long)
        for i, row in enumerate(rows):
            ids[i, : 1 + len(row)] = torch.tensor([self._start, *row])
            mask[i, : 1 + len(row)] = 1
        ids, mask = ids.to(self.device), mask.to(self.device)
        with torch.no_grad():
            logits = self._model(input_ids=ids, attention_mask=mask).logits.float()
        lp = torch.log_softmax(logits[:, :-1], dim=-1).gather(-1, ids[:, 1:].unsqueeze(-1))
        table: list[list[float]] = lp.squeeze(-1).tolist()
        return [table[i][: len(row)] for i, row in enumerate(rows)]

    def segment_logprobs(
        self, segments: Sequence[str], separators: Sequence[str] | None = None
    ) -> list[SegmentLogprob]:
        if not segments:
            return []
        seps = list(separators) if separators is not None else ["", *[" "] * (len(segments) - 1)]
        if len(seps) != len(segments):
            raise ValueError(f"{len(seps)} separators for {len(segments)} segments")
        pieces = [sep + seg for sep, seg in zip(seps, segments, strict=True)]
        ends: list[int] = []
        for piece in pieces:
            ends.append((ends[-1] if ends else 0) + len(piece))
        enc = self.tokenizer("".join(pieces), add_special_tokens=False, return_offsets_mapping=True)
        ids: list[int] = enc["input_ids"]
        offsets: list[tuple[int, int]] = enc["offset_mapping"]
        window = max(1, self.max_tokens - 1)
        token_lp: list[float] = []
        for start in range(0, len(ids), window):
            token_lp.extend(self._logprobs([ids[start : start + window]])[0])
        cond = [0.0] * len(segments)
        n_cond = [0] * len(segments)
        for (char, _), lp in zip(offsets, token_lp, strict=True):
            i = min(bisect.bisect_right(ends, char), len(segments) - 1)
            cond[i] += lp
            n_cond[i] += 1
        alone: list[list[int]] = [
            self.tokenizer(p, add_special_tokens=False)["input_ids"][:window] for p in pieces
        ]
        uncond: list[float] = []
        for start in range(0, len(alone), self.batch_size):
            batch = alone[start : start + self.batch_size]
            uncond.extend(sum(row) for row in self._logprobs(batch))
        return [
            SegmentLogprob(cond=c, uncond=u, n_cond=n, n_uncond=len(a))
            for c, u, n, a in zip(cond, uncond, n_cond, alone, strict=True)
        ]
