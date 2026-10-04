"""Enron loader: sent folders only, quoted text cut, short bodies skipped (synthetic fixtures)."""

from __future__ import annotations

import io
import tarfile
from pathlib import Path

from purelane_bench.data.sources import SourceInfo
from purelane_bench.data.sources.enron import authored_text, is_sent, load, parse_message
from purelane_bench.schema import Domain

INFO = SourceInfo(source_id="enron", domain=Domain.EMAIL, license="none stated")
LONG = " ".join(f"word{i}" for i in range(45))


def plain(subject: str, body: str) -> bytes:
    return (
        f"From: a@corp.example\nTo: b@corp.example\nSubject: {subject}\n"
        f"Content-Type: text/plain; charset=us-ascii\n\n{body}\n"
    ).encode()


HTML_ONLY = (
    b"From: a@corp.example\nSubject: html\nMIME-Version: 1.0\n"
    b'Content-Type: multipart/alternative; boundary="b"\n\n'
    b"--b\nContent-Type: text/html\n\n<p>" + LONG.encode() + b"</p>\n--b--\n"
)

MESSAGES = {
    "maildir/allen-p/_sent_mail/1.": plain("Budget", LONG + "\n> quoted line\n"),
    "maildir/allen-p/_sent_mail/2.": plain("Short", "Too short."),
    "maildir/allen-p/inbox/3.": plain("Inbox", LONG),
    "maildir/allen-p/sent_items/4.": HTML_ONLY,
    "maildir/allen-p/sent/5.": plain("", LONG + "\n-----Original Message-----\nold text"),
}


def make_tar(tmp_path: Path) -> Path:
    path = tmp_path / "enron.tar.gz"
    with tarfile.open(path, "w:gz") as tar:
        dir_info = tarfile.TarInfo("maildir/allen-p")
        dir_info.type = tarfile.DIRTYPE
        tar.addfile(dir_info)
        for name, data in MESSAGES.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return path


def test_tarball_keeps_authored_sent_mail(tmp_path: Path) -> None:
    docs = list(load(make_tar(tmp_path), INFO))
    assert [d.doc_id for d in docs] == ["maildir/allen-p/_sent_mail/1.", "maildir/allen-p/sent/5."]
    assert docs[0].text.startswith("Budget\n\nword0")
    assert "quoted line" not in docs[0].text
    assert docs[1].text.startswith("word0")
    assert "old text" not in docs[1].text
    assert docs[0].domain is Domain.EMAIL


def test_extracted_directory(tmp_path: Path) -> None:
    root = tmp_path / "maildir"
    for name, data in MESSAGES.items():
        file = tmp_path / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(data)
    docs = list(load(root, INFO))
    assert [d.doc_id for d in docs] == ["maildir/allen-p/_sent_mail/1.", "maildir/allen-p/sent/5."]


def test_helpers() -> None:
    assert is_sent("maildir/x/_sent_mail/1.")
    assert not is_sent("maildir/x/inbox/1.")
    assert not is_sent("maildir/_sent_mail")  # a folder name in the last part is the file
    assert authored_text("Hi\n> old\n---------------------- Forwarded by x\nmore") == "Hi"
    assert parse_message(HTML_ONLY) is None
