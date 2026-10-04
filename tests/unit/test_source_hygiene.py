"""No invisible or bidirectional control characters in tracked source (Trojan Source, CWE-838).

Tests and code that need such characters write them as escapes (``"\\u200b"``), so a reviewer
can see them. Bandit's B613 covers bidi controls; this also covers zero-width, BOM and tag
characters.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

ROOT = Path(__file__).parents[2]
INVISIBLE = set("\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069\u200e\u200f")
INVISIBLE |= set("\u200b\u200c\u200d\u2060\ufeff")


def _tracked_text_files() -> list[Path]:
    out = subprocess.run(
        ["git", "ls-files", "*.py", "*.md", "*.toml", "*.yml", "*.yaml", "*.json"],  # noqa: S607
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    return [ROOT / f for f in out.stdout.split()]


def test_no_invisible_characters_in_tracked_files() -> None:
    offenders = []
    for path in _tracked_text_files():
        text = path.read_text(encoding="utf-8")
        for n, line in enumerate(text.splitlines(), start=1):
            if any(c in INVISIBLE or 0xE0000 <= ord(c) <= 0xE007F for c in line):
                offenders.append(f"{path.relative_to(ROOT)}:{n}")
    assert offenders == []
