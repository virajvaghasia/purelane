"""Seeded randomness (PLAN §12.5): every random choice in the benchmark goes through here."""

from __future__ import annotations

import random


def seeded_rng(*parts: object) -> random.Random:
    """A generator seeded from ``parts`` (for example the global seed, a group id, a kind).

    The parts are joined into a string, which ``random.Random`` hashes with SHA-512, so the
    stream is identical across processes and Python versions. This is for reproducibility,
    not security; nothing here may be used for secrets.
    """
    return random.Random(":".join(str(p) for p in parts))  # noqa: S311  # nosec B311
