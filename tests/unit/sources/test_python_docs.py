"""Python docs loader on a synthetic text archive and directory."""

from __future__ import annotations

import io
import tarfile
from pathlib import Path

from purelane_bench.data.sources import SourceInfo
from purelane_bench.data.sources.python_docs import load
from purelane_bench.schema import Domain

INFO = SourceInfo(source_id="python_docs", domain=Domain.TECHNICAL, license="PSF-2.0")
ROOT = "python-3.10.1-docs-text"
FILES = {
    f"{ROOT}/library/os.txt": "Do not call os.system with user input.",
    f"{ROOT}/howto/logging.txt": "Configure logging once.",
    f"{ROOT}/whatsnew/3.10.txt": "New things.",
    f"{ROOT}/c-api/init.txt": "C API.",
    f"{ROOT}/license.txt": "License text.",
    f"{ROOT}/library/notes.rst": "Not text output.",
}


def make_archive(path: Path) -> None:
    with tarfile.open(path, "w:bz2") as archive:
        dir_info = tarfile.TarInfo(f"{ROOT}/library")
        dir_info.type = tarfile.DIRTYPE
        archive.addfile(dir_info)
        for name, text in FILES.items():
            data = text.encode("utf-8")
            info = tarfile.TarInfo(name)
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))


def test_archive_keeps_only_documentation_sections(tmp_path: Path) -> None:
    archive = tmp_path / "docs.tar.bz2"
    make_archive(archive)
    docs = {d.doc_id: d.text for d in load(archive, INFO)}
    assert docs == {
        "library/os.txt": "Do not call os.system with user input.",
        "howto/logging.txt": "Configure logging once.",
    }


def test_extracted_directory(tmp_path: Path) -> None:
    for name, text in FILES.items():
        file = tmp_path / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text, encoding="utf-8")
    docs = [d.doc_id for d in load(tmp_path / ROOT, INFO)]
    assert docs == ["howto/logging.txt", "library/os.txt"]
    assert [d.doc_id for d in load(tmp_path, INFO)] == docs
