"""SourceInfo stamps manifest fields onto every document."""

from purelane_bench.data.sources import SourceInfo
from purelane_bench.schema import Domain


def test_doc_carries_manifest_fields() -> None:
    info = SourceInfo(source_id="python_docs", domain=Domain.TECHNICAL, license="PSF-2.0")
    d = info.doc("library/os.txt", "Text.")
    assert d.source_ref == "sources.json#python_docs/library/os.txt"
    assert (d.domain, d.license, d.html, d.pa) == (Domain.TECHNICAL, "PSF-2.0", False, False)
