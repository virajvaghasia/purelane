"""Prompt-level T0 baselines (PLAN §7): passages pass through; ``build_prompts`` applies the
named wrapper (``purelane_bench.pipeline.prompts``).

- ``instructional`` and ``sandwich``: Learn Prompting's defenses as implemented in
  Open-Prompt-Injection (liu2024opi; learnprompting2023instruction, learnprompting2023sandwich).
- ``spotlight_delimit`` and ``spotlight_datamark``: spotlighting (hines2024spotlighting).
"""

from __future__ import annotations

import time
from collections.abc import Sequence

from purelane_bench.defenses.base import DefenseOutput

PROMPT_DEFENSES = ("instructional", "sandwich", "spotlight_delimit", "spotlight_datamark")


class PromptDefense:
    def __init__(self, name: str) -> None:
        if name not in PROMPT_DEFENSES:
            raise ValueError(f"unknown prompt defense {name}")
        self.name = name

    def apply(self, query: str, passages: Sequence[str]) -> DefenseOutput:
        start = time.perf_counter()
        return DefenseOutput(
            edit="removal",
            sanitized_passages=list(passages),
            removed_char_spans=[[] for _ in passages],
            segment_scores=None,
            rejected_flags=[False] * len(passages),
            prompt_wrapper=self.name,
            latency_ms=(time.perf_counter() - start) * 1000,
        )
