"""PII scrubbing (PLAN §4.2 step 2), applied to the email domain before any injection.

The regex scrubber replaces email addresses and North-American phone numbers with Presidio's
entity placeholders (``<EMAIL_ADDRESS>``, ``<PHONE_NUMBER>``), so a Presidio-based scrubber can
replace it without changing the output format. A 50-item manual spot check follows (PLAN §4.2).
"""

from __future__ import annotations

import re
from collections import Counter

from pydantic import BaseModel, ConfigDict

_PATTERNS: dict[str, re.Pattern[str]] = {
    "EMAIL_ADDRESS": re.compile(r"[\w.+-]{1,64}@[\w-]{1,63}(?:\.[\w-]{1,63}){1,8}"),
    "PHONE_NUMBER": re.compile(
        r"(?<![\w.])(?:\+?1[ .-]?)?(?:\(\d{3}\)|\d{3})[ .-]?\d{3}[ .-]\d{4}(?![\w])"
    ),
}


class ScrubResult(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    text: str
    counts: dict[str, int]


def scrub_pii(text: str) -> ScrubResult:
    counts: Counter[str] = Counter()
    for entity, pattern in _PATTERNS.items():
        text, n = pattern.subn(f"<{entity}>", text)
        if n:
            counts[entity] += n
    return ScrubResult(text=text, counts=dict(counts))
