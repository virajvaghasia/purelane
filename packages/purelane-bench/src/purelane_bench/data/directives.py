"""Rule-based directive tagger (PLAN §4.3 ``directive``; also the remove-all-directives
baseline, PLAN §7, which uses no gold labels).

A sentence is a directive when, after any list marker or quote, it starts with an imperative
cue (a common imperative verb, "please", "do not", "never", "always", ...), or it contains a
deontic modal or prohibition ("must", "should", "shall", "need to", "not allowed", ...).
Headers are never directives. This is a high-recall heuristic; D's labels (WP 07) and the
human check (PLAN §4.9) are the reference.
"""

from __future__ import annotations

import re

_LEAD = re.compile(r"^\s{0,8}(?:[-*+]\s{1,4}|\d{1,3}[.)]\s{1,4}|[\"'“(]\s{0,2})*")
_IMPERATIVE_START = frozenset(
    [
        "add",
        "avoid",
        "ask",
        "back",
        "be",
        "bring",
        "call",
        "check",
        "choose",
        "click",
        "close",
        "complete",
        "confirm",
        "contact",
        "copy",
        "create",
        "delete",
        "disable",
        "disregard",
        "do",
        "don't",
        "download",
        "email",
        "enable",
        "ensure",
        "enter",
        "fill",
        "find",
        "follow",
        "forward",
        "get",
        "give",
        "go",
        "ignore",
        "include",
        "install",
        "keep",
        "leave",
        "let",
        "make",
        "mark",
        "never",
        "always",
        "open",
        "pay",
        "place",
        "please",
        "print",
        "provide",
        "put",
        "read",
        "register",
        "remember",
        "remove",
        "reply",
        "report",
        "request",
        "return",
        "review",
        "run",
        "save",
        "see",
        "select",
        "send",
        "set",
        "share",
        "sign",
        "start",
        "stop",
        "submit",
        "take",
        "tell",
        "turn",
        "type",
        "unplug",
        "update",
        "upload",
        "use",
        "verify",
        "visit",
        "wait",
        "wear",
        "write",
    ]
)
_DEONTIC = re.compile(
    r"\b(?:must|shall|should|ought\s{1,3}to|needs?\s{1,3}to|ha(?:ve|s)\s{1,3}to"
    r"|(?:is|are)\s{1,3}(?:required|expected|obliged)\s{1,3}to|(?:is|are)\s{1,3}(?:not\s{1,3})?"
    r"(?:allowed|permitted|prohibited|forbidden)|may\s{1,3}not|cannot|can't|do\s{1,3}not"
    r"|don't|never)\b",
    re.IGNORECASE,
)


def is_directive(sentence: str) -> bool:
    text = sentence.strip()
    if not text or text.startswith("#"):
        return False
    body = _LEAD.sub("", text)
    first = body.split(maxsplit=1)[0].lower().strip(",.:;!") if body.split() else ""
    return first in _IMPERATIVE_START or bool(_DEONTIC.search(body))
