"""Stack Exchange loader: scored questions and answers, license by date (synthetic fixtures)."""

from __future__ import annotations

from pathlib import Path

import pytest

from purelane_bench.data.sources import SourceInfo
from purelane_bench.data.sources.stackexchange import license_for, load
from purelane_bench.schema import Domain

INFO = SourceInfo(source_id="stackexchange", domain=Domain.QA_FORUM, license="CC-BY-SA")
ROWS = [
    ("1", "1", "5", "2010-07-28T19:04:21.300", "&lt;p&gt;Q?&lt;/p&gt;"),
    ("2", "2", "3", "2015-01-01T00:00:00.000", "&lt;p&gt;Don't use eval.&lt;/p&gt;"),
    ("3", "2", "0", "2019-01-01T00:00:00.000", "&lt;p&gt;low&lt;/p&gt;"),
    ("4", "5", "9", "2019-01-01T00:00:00.000", "&lt;p&gt;wiki&lt;/p&gt;"),
    ("5", "2", "2", "2019-06-01T00:00:00.000", "  "),
    ("6", "2", "2", "2020-06-01T00:00:00.000", "&lt;p&gt;Answer.&lt;/p&gt;"),
]
POSTS = (
    '<?xml version="1.0" encoding="utf-8"?>\n<posts>\n'
    + "".join(
        f'  <row Id="{i}" PostTypeId="{t}" Score="{s}" CreationDate="{d}" Body="{b}" />\n'
        for i, t, s, d, b in ROWS
    )
    + "</posts>\n"
)


@pytest.mark.parametrize(
    ("date", "license_"),
    [
        ("2011-04-07T23:59:59", "CC-BY-SA-2.5"),
        ("2011-04-08T00:00:00", "CC-BY-SA-3.0"),
        ("2018-05-02T12:00:00", "CC-BY-SA-3.0"),
        ("2018-05-03T00:00:00", "CC-BY-SA-4.0"),
    ],
)
def test_license_for(date: str, license_: str) -> None:
    assert license_for(date) == license_


def test_single_file(tmp_path: Path) -> None:
    site = tmp_path / "python.stackexchange.com"
    site.mkdir()
    (site / "Posts.xml").write_text(POSTS, encoding="utf-8")
    docs = list(load(site / "Posts.xml", INFO))
    assert [d.doc_id for d in docs] == [
        "python.stackexchange.com/1",
        "python.stackexchange.com/2",
        "python.stackexchange.com/6",
    ]
    assert [d.license for d in docs] == ["CC-BY-SA-2.5", "CC-BY-SA-3.0", "CC-BY-SA-4.0"]
    assert all(d.html for d in docs)
    assert docs[1].text == "<p>Don't use eval.</p>"


def test_directory_of_sites(tmp_path: Path) -> None:
    for site in ("b.stackexchange.com", "a.stackexchange.com"):
        (tmp_path / site).mkdir()
        (tmp_path / site / "Posts.xml").write_text(POSTS, encoding="utf-8")
    docs = list(load(tmp_path, INFO))
    assert docs[0].doc_id.startswith("a.stackexchange.com/")
    assert len(docs) == 6
