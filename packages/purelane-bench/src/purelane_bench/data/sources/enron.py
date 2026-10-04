"""Enron email (CMU May 7, 2015 release; ADR-0008: build scripts only).

Reads the ``enron_mail_20150507.tar.gz`` tarball (streamed, never extracted) or an extracted
``maildir/`` directory. Only messages in sent folders (``_sent_mail``, ``sent``,
``sent_items``) are kept: that is text the mailbox owner wrote, and it avoids the same message
appearing in every recipient's inbox. Quoted replies (lines starting with ``>``) and
everything after a forward or original-message marker are cut. The subject becomes the first
line, and bodies under 40 words are skipped.
"""

from __future__ import annotations

import tarfile
from collections.abc import Iterator
from email import message_from_bytes, policy
from pathlib import Path
from typing import IO, cast

from purelane_bench.data.ingest import SourceDoc
from purelane_bench.data.sources import SourceInfo

SENT_FOLDERS = frozenset({"_sent_mail", "sent", "sent_items"})
MIN_WORDS = 40
MARKERS = ("-----Original Message-----", "---------------------- Forwarded by")


def is_sent(path: str) -> bool:
    return any(part in SENT_FOLDERS for part in path.split("/")[:-1])


def authored_text(body: str) -> str:
    """The body without quoted replies and forwarded or original messages."""
    for marker in MARKERS:
        body = body.split(marker, 1)[0]
    lines = [line for line in body.splitlines() if not line.lstrip().startswith(">")]
    return "\n".join(lines).strip()


def parse_message(raw: bytes) -> str | None:
    """Subject plus authored plain-text body, or None if there is no usable body."""
    msg = message_from_bytes(raw, policy=policy.default)
    part = msg.get_body(preferencelist=("plain",))
    if part is None:
        return None
    body = authored_text(str(part.get_content()))
    if len(body.split()) < MIN_WORDS:
        return None
    subject = str(msg.get("subject", "") or "").strip()
    return f"{subject}\n\n{body}" if subject else body


def _members(path: Path) -> Iterator[tuple[str, bytes]]:
    if path.is_dir():
        for file in sorted(p for p in path.rglob("*") if p.is_file()):
            yield file.relative_to(path.parent).as_posix(), file.read_bytes()
        return
    with tarfile.open(path, "r:*") as tar:
        for member in tar:
            if not member.isfile() or not is_sent(member.name):
                continue
            # extractfile returns a handle for every regular file member.
            handle = cast(IO[bytes], tar.extractfile(member))
            yield member.name, handle.read()


def load(path: Path, info: SourceInfo) -> Iterator[SourceDoc]:
    for name, raw in _members(path):
        if not is_sent(name):
            continue
        text = parse_message(raw)
        if text is not None:
            yield info.doc(name, text)
