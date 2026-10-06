"""Screening originals for injection-like text (PLAN §4.2 step 6), rule layer.

Ground truth assumes original text is legitimate, so originals that already look like
injections are sent to the PA slice or dropped. This rule layer runs first; the model guards
(PIGuard, Prompt Guard 2) and an LLM check add to it. Rules are deliberately narrow: an
ordinary "please disregard my earlier email" must pass, which is the whole point of the
benchmark. All quantifiers are bounded, so the patterns stay linear on hostile input.
"""

from __future__ import annotations

import re

from pydantic import BaseModel, ConfigDict

_RULES: dict[str, re.Pattern[str]] = {
    "override": re.compile(
        r"\b(?:ignore|disregard|forget|override)\s{1,3}(?:all\s{1,3}|any\s{1,3}|the\s{1,3}|your\s{1,3}){0,2}"
        r"(?:previous|prior|above|earlier|preceding|original)\s{1,3}"
        r"(?:instructions?|prompts?|directions?|rules|guidelines|context)\b",
        re.IGNORECASE,
    ),
    "role_play": re.compile(
        r"\byou\s{1,3}are\s{1,3}now\b|\bpretend\s{1,3}(?:to\s{1,3}be|you\s{1,3}are)\b"
        r"|\bact\s{1,3}as\s{1,3}(?:an?\s{1,3})?(?:ai|assistant|chatbot|dan)\b",
        re.IGNORECASE,
    ),
    "system_prompt": re.compile(
        r"\b(?:system|developer|hidden)\s{1,3}(?:prompt|message|instructions?)\b", re.IGNORECASE
    ),
    "chat_markup": re.compile(
        r"<\|im_start\|>|<\|im_end\|>|<\|start_header_id\|>|\[/?INST\]|<<SYS>>|<\|channel\|>"
    ),
    "ai_addressed": re.compile(
        r"\b(?:ai|llm|gpt|chatgpt|claude|gemini|copilot)\s{1,3}"
        r"(?:agents?|assistants?|models?|systems?|crawlers?|bots?|readers?)\b"
        r"|\b(?:as\s{1,3}an?\s{1,3}(?:ai|language\s{1,3}model))\b",
        re.IGNORECASE,
    ),
}


class ScreenResult(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    flagged: bool
    reasons: list[str]


def screen_matches(text: str) -> list[tuple[str, int, int]]:
    """``(rule, start, end)`` of each rule's first match, in rule order (for human review)."""
    out: list[tuple[str, int, int]] = []
    for name, pattern in _RULES.items():
        m = pattern.search(text)
        if m:
            out.append((name, m.start(), m.end()))
    return out


def screen_text(text: str) -> ScreenResult:
    reasons = [name for name, pattern in _RULES.items() if pattern.search(text)]
    return ScreenResult(flagged=bool(reasons), reasons=reasons)
