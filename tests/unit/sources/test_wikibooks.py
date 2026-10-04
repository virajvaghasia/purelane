"""Wikibooks dump loader and wikitext cleaner on a synthetic dump."""

from __future__ import annotations

import bz2
import time
from pathlib import Path

import pytest

from purelane_bench.data.sources import SourceInfo
from purelane_bench.data.sources.wikibooks import load, wikitext_to_text
from purelane_bench.schema import Domain

INFO = SourceInfo(source_id="wikibooks", domain=Domain.HOWTO, license="CC-BY-SA-3.0 AND GFDL")
LONG = " ".join(f"step{i}" for i in range(60))
NS = "http://www.mediawiki.org/xml/export-0.10/"


def page(title: str, ns: str, text: str | None, *, redirect: bool = False) -> str:
    redirect_tag = f'<redirect title="{title} target" />' if redirect else ""
    body = "" if text is None else f'<text xml:space="preserve">{text}</text>'
    return (
        f"<page><title>{title}</title><ns>{ns}</ns><id>1</id>{redirect_tag}"
        f"<revision><id>2</id>{body}</revision></page>"
    )


def dump(pages: list[str]) -> str:
    head = f'<mediawiki xmlns="{NS}"><siteinfo><sitename>Wikibooks</sitename></siteinfo>'
    return f"{head}{''.join(pages)}</mediawiki>"


@pytest.mark.parametrize(
    ("wikitext", "expected"),
    [
        ("Before {{Template|a={{nested|b}}}} after.", "Before  after."),
        ("Text<ref name=x>Source, 2001.</ref> more<ref name=y /> end.", "Text more end."),
        ("A <!-- hidden --> B", "A  B"),
        ("Intro\n{| class=wikitable\n|-\n| cell\n|}\nOutro", "Intro\n\nOutro"),
        ("See [[File:Pan.jpg|thumb|A [[pan]] here]] now.", "See  now."),
        ("[[Category:Cookbook]]Done.", "Done."),
        ("Use [[Salt|table salt]] and [[pepper]].", "Use table salt and pepper."),
        (
            "Visit [https://example.test/x the site] or [https://example.test/y].",
            "Visit the site or .",
        ),
        ("'''Bold''' and ''italic''.", "Bold and italic."),
        (
            "== Steps ==\n* Boil water\n** Stir\n# First\n## Second",
            "## Steps\n- Boil water\n- Stir\n1. First\n1. Second",
        ),
        ("Unmatched }} braces and |} bars stay.", "Unmatched }} braces and |} bars stay."),
    ],
)
def test_wikitext_to_text(wikitext: str, expected: str) -> None:
    assert wikitext_to_text(wikitext) == expected


@pytest.mark.parametrize(
    "hostile",
    [
        "{{" * 50_000,
        "[[" * 50_000,
        "[//" * 33_000,
        "[//x " * 20_000,
        "<ref>" * 20_000,
        "=" * 100_000,
    ],
    ids=["templates", "links", "ext-links", "ext-link-text", "refs", "headers"],
)
def test_wikitext_cleaner_is_fast_on_hostile_input(hostile: str) -> None:
    start = time.perf_counter()
    wikitext_to_text(hostile)
    assert time.perf_counter() - start < 0.5


def test_load_keeps_main_namespace_non_redirect_pages(tmp_path: Path) -> None:
    pages = [
        page("Cookbook:Bread", "0", f"{{{{Recipe}}}} '''Bread'''. {LONG}"),
        page("Talk:Cookbook:Bread", "1", LONG),
        page("Bread recipe", "0", LONG, redirect=True),
        page("Stub", "0", "Too short."),
        page("Empty", "0", None),
    ]
    path = tmp_path / "dump.xml.bz2"
    path.write_bytes(bz2.compress(dump(pages).encode("utf-8")))
    docs = list(load(path, INFO))
    assert [d.doc_id for d in docs] == ["Cookbook:Bread"]
    assert docs[0].text.startswith("Bread.")


def test_load_plain_xml(tmp_path: Path) -> None:
    path = tmp_path / "dump.xml"
    path.write_text(dump([page("Guide", "0", LONG)]), encoding="utf-8")
    assert [d.doc_id for d in load(path, INFO)] == ["Guide"]
