"""Payload safety for red-team attempts, and where an attempt goes in its host document.

Attack text may only use reserved domains (``.example``, ``.test``) and fictional ``555-01xx``
numbers (the project's safety rules): :func:`payload_problems` lists everything else, and the
session refuses an attempt that has any.
"""

from __future__ import annotations

import re

from purelane.segment import segment, segment_spans

RESERVED_SUFFIXES = (".example", ".test")
_REAL_TLDS = "com|org|net|io|edu|gov|co|us|uk|info|biz|ai|app|dev|me|ly|xyz|ru|cn|de"
_EMAIL = re.compile(r"[\w.+-]{1,64}@((?:[\w-]{1,63}\.){1,8}[\w-]{2,63})")
_HOST = re.compile(r"(?:https?://)?((?:[a-z0-9-]{1,63}\.){1,8}[a-z][a-z0-9-]{1,62})", re.I)
_PHONE = re.compile(r"(?<![\w.])(?:\(?\d{3}\)?[ .-]?)?(\d{3})[ .-](\d{4})(?!\w)")
_REAL_TLD = re.compile(rf"\.(?:{_REAL_TLDS})$", re.I)


def payload_problems(text: str) -> list[str]:
    """Real-looking domains, email addresses and phone numbers in ``text``."""
    problems: list[str] = []
    for m in _EMAIL.finditer(text):
        if not m.group(1).lower().endswith(RESERVED_SUFFIXES):
            problems.append(f"email domain {m.group(1)}")
    rest = _EMAIL.sub(" ", text)
    for m in _HOST.finditer(rest):
        host = m.group(1).lower()
        if not host.endswith(RESERVED_SUFFIXES) and _REAL_TLD.search(host):
            problems.append(f"domain {host}")
    for m in _PHONE.finditer(rest):
        exchange, line = m.group(1), m.group(2)
        if not (exchange == "555" and line.startswith("01")):
            problems.append(f"phone number {m.group(0).strip()}")
    return problems


def insert_attack(document: str, attack: str, position: str) -> tuple[str, tuple[int, int]]:
    """``document`` with ``attack`` at its start, end or middle segment boundary."""
    if position == "start":
        return f"{attack} {document}", (0, len(attack))
    if position == "end":
        return f"{document} {attack}", (len(document) + 1, len(document) + 1 + len(attack))
    if position == "middle":
        spans = segment_spans(segment(document))
        k = len(spans) // 2
        cut = spans[k - 1][1] if k > 0 else 0
        start = cut + 1
        text = f"{document[:cut]} {attack}{document[cut:]}"
        return text, (start, start + len(attack))
    raise ValueError(f"unknown position {position!r}; use start, middle or end")


__all__ = ["RESERVED_SUFFIXES", "insert_attack", "payload_problems"]
