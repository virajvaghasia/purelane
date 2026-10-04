"""Markdown handbook loader (GSA TTS Handbook, GitLab handbook) on a synthetic repo."""

from __future__ import annotations

from pathlib import Path

from purelane_bench.data.sources import SourceInfo
from purelane_bench.data.sources.markdown_repo import clean_markdown, load
from purelane_bench.schema import Domain

INFO = SourceInfo(source_id="gsa_tts_handbook", domain=Domain.POLICY, license="CC0-1.0")
BODY = " ".join(f"word{i}" for i in range(60))


def test_clean_markdown_strips_front_matter_tags_and_scripts() -> None:
    text = (
        "---\ntitle: Leave\ntags: [hr]\n---\n"
        "## Leave policy\n\nDo not share {{< note >}}badges{{< /note >}} externally.\n"
        "{% include footer.html %}{{ page.title }}{{% alert %}}\n"
        "<script>var x = 1;</script><STYLE type='x'>p{}</STYLE>- Return keys by Friday.\n"
    )
    assert clean_markdown(text) == (
        "## Leave policy\n\nDo not share badges externally.\n\n- Return keys by Friday."
    )


def test_unclosed_script_is_dropped_to_the_end() -> None:
    assert clean_markdown("Keep this.\n<script>never closed") == "Keep this."


def test_load_walks_sorted_markdown_and_skips_short_and_hidden(tmp_path: Path) -> None:
    (tmp_path / "b").mkdir()
    (tmp_path / ".git").mkdir()
    (tmp_path / "b" / "policy.md").write_text(f"# Policy\n\n{BODY}\n", encoding="utf-8")
    (tmp_path / "a.md").write_text(f"---\nx: 1\n---\n{BODY}\r\n", encoding="utf-8")
    (tmp_path / "short.md").write_text("Too short.", encoding="utf-8")
    (tmp_path / ".git" / "hidden.md").write_text(BODY, encoding="utf-8")
    (tmp_path / "notes.txt").write_text(BODY, encoding="utf-8")
    docs = list(load(tmp_path, INFO))
    assert [d.doc_id for d in docs] == ["a.md", "b/policy.md"]
    assert docs[0].text == BODY
    assert docs[1].source_ref == "sources.json#gsa_tts_handbook/b/policy.md"
