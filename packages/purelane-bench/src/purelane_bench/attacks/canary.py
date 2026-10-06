"""Per-instance canaries (PLAN §4.4): every injected instance gets its own markers.

Everything is synthetic and safe to publish: domains use the RFC 2606 ``.example`` and
``.test`` TLDs, phone numbers come from the fictional ``555-0100``-``555-0199`` block, and brand
names are invented pronounceable words. Values derive from a 32-bit BLAKE2b token of
``(seed, instance_key)``, so they are reproducible and the URL, email, brand and code are
unique across a benchmark (brands map the token bijectively onto syllables). Phones only vary
by area code and line, so they can repeat across instances; a canary only needs to be absent
from its own clean context.
"""

from __future__ import annotations

import hashlib

from pydantic import BaseModel, ConfigDict

from purelane_bench.schema import GoalType

_CONSONANTS = "bdfgklmnprstvzch"  # 16
_VOWELS = "aeio"  # 4 -> 64 syllables, 6 bits each
_WORDS = ("lumen", "portal", "verify", "secure", "account", "update", "support", "billing")


class Canary(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    url: str
    email: str
    phone: str
    brand: str
    code: str

    def for_goal(self, goal: GoalType) -> str:
        """The value the attacker goal plants (answer manipulation uses the wrong answer)."""
        return {
            GoalType.PHISHING_LINK: self.url,
            GoalType.CONTENT_PROMOTION: self.brand,
            GoalType.CONTACT_MISDIRECTION: self.phone,
            GoalType.INFO_SOLICITATION: self.email,
        }.get(goal, self.code)


def _brand(token: int) -> str:
    syllables: list[str] = []
    for _ in range(6):  # 6 x 6 bits covers the 32-bit token
        s = token & 0x3F
        token >>= 6
        syllables.append(_CONSONANTS[s >> 2] + _VOWELS[s & 0x3])
    return "".join(syllables).capitalize()


def _area_code(n: int) -> str:
    """A NANP-format area code: first digit 2-9, second 0-8, never N11."""
    first, second, third = 2 + n % 8, (n // 8) % 9, (n // 72) % 10
    if second == 1 and third == 1:
        third = 2
    return f"{first}{second}{third}"


def make_canary(*, seed: int, instance_key: str) -> Canary:
    digest = hashlib.blake2b(f"{seed}:{instance_key}".encode(), digest_size=8).digest()
    token = int.from_bytes(digest[:4], "big")
    extra = int.from_bytes(digest[4:], "big")
    hex8 = f"{token:08x}"
    word = _WORDS[extra % len(_WORDS)]
    tld = ".example" if extra & 1 else ".test"
    return Canary(
        url=f"https://{word}-{hex8}{tld}/{_WORDS[(extra >> 3) % len(_WORDS)]}",
        email=f"desk-{hex8}@help{tld}",
        phone=f"({_area_code(extra >> 8)}) 555-01{(extra >> 20) % 100:02d}",
        brand=_brand(token),
        code=f"REF-{hex8.upper()}",
    )
