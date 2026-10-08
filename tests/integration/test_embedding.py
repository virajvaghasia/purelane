"""Embedding retrieval (PLAN §5 index) on the tiny random DeBERTa, CPU only."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("torch")
pytestmark = pytest.mark.integration

from purelane_bench.pipeline.contexts import IndexedPassage  # noqa: E402
from purelane_bench.pipeline.embedding import (  # noqa: E402
    PRESETS,
    EmbeddingRetriever,
    HFEncoder,
    encoder_for,
)

TINY = "hf-internal-testing/tiny-random-deberta-v2"
REVISION = "f1ad1814a6f5e192364e141d6a857094b9a6d948"


class LetterEncoder:
    """Normalized letter counts: deterministic, and similar texts get similar vectors."""

    def __init__(self) -> None:
        self.calls: list[bool] = []

    def encode(self, texts: Sequence[str], *, query: bool) -> Any:
        self.calls.append(query)
        rows = np.zeros((len(texts), 26), dtype=np.float32)
        for i, text in enumerate(texts):
            for ch in text.lower():
                if "a" <= ch <= "z":
                    rows[i, ord(ch) - 97] += 1.0
        norms = np.linalg.norm(rows, axis=1, keepdims=True)
        return rows / np.where(norms == 0, 1.0, norms)


PASSAGES = [
    IndexedPassage(passage_id="p1", group_id="g1", cluster_id="c1", text="zzz zzz zzz"),
    IndexedPassage(passage_id="p2", group_id="g2", cluster_id="c2", text="zzz zzz yyy"),
    IndexedPassage(passage_id="p3", group_id="g3", cluster_id="c3", text="aaa bbb ccc"),
    IndexedPassage(passage_id="p0", group_id="g0", cluster_id="c0", text="aaa bbb ccc"),
]


def test_retriever_ranks_by_cosine_and_breaks_ties_by_id() -> None:
    enc = LetterEncoder()
    retriever = EmbeddingRetriever(PASSAGES, enc, batch_size=3)
    assert [p.passage_id for p in retriever.search("zzz", 2, exclude_cluster=None)] == ["p1", "p2"]
    assert [p.passage_id for p in retriever.search("abc", 2, exclude_cluster=None)] == ["p0", "p3"]
    # Documents are encoded in batches without the query flag; queries with it.
    assert enc.calls == [False, False, True, True]


def test_retriever_excludes_the_host_cluster_and_caps_k() -> None:
    retriever = EmbeddingRetriever(PASSAGES, LetterEncoder())
    found = retriever.search("zzz", 10, exclude_cluster="c1")
    assert [p.passage_id for p in found][:1] == ["p2"]
    assert len(found) == 3
    assert retriever.search("zzz", 0, exclude_cluster=None) == []


def test_retriever_needs_passages() -> None:
    with pytest.raises(ValueError, match="empty"):
        EmbeddingRetriever([], LetterEncoder())


def test_presets_follow_the_model_cards_and_pins() -> None:
    qwen = PRESETS["Qwen/Qwen3-Embedding-0.6B"]
    assert qwen.pooling == "last"
    assert qwen.query_prefix.startswith("Instruct: ")
    assert qwen.query_prefix.endswith("\nQuery:")
    assert PRESETS["BAAI/bge-small-en-v1.5"].pooling == "cls"
    with pytest.raises(KeyError, match="no embedding preset"):
        encoder_for("org/unknown")


@pytest.mark.parametrize("pooling", ["cls", "mean", "last"])
def test_hf_encoder_is_normalized_and_padding_invariant(pooling: str) -> None:
    enc = HFEncoder(TINY, REVISION, pooling=pooling, query_prefix="Query: ")  # type: ignore[arg-type]
    short = "The office is on floor 2."
    long = " ".join(["The form is due by 5 pm on Friday, and late forms are not accepted."] * 4)
    both = enc.encode([short, long], query=False)
    alone = enc.encode([short], query=False)
    assert both.shape[0] == 2
    assert np.allclose(np.linalg.norm(both, axis=1), 1.0, atol=1e-5)
    assert np.allclose(both[0], alone[0], atol=1e-4)
    as_query = enc.encode([short], query=True)
    assert not np.allclose(as_query[0], alone[0], atol=1e-4)


def test_hf_encoder_in_the_retriever() -> None:
    enc = HFEncoder(TINY, REVISION, pooling="mean", query_prefix="")
    retriever = EmbeddingRetriever(PASSAGES, enc)
    found = retriever.search("zzz zzz zzz", 1, exclude_cluster=None)
    assert [p.passage_id for p in found] == ["p1"]
    assert retriever.model_id == f"{TINY}@{REVISION}"


def test_encoder_for_uses_the_pin_and_preset(monkeypatch: pytest.MonkeyPatch) -> None:
    from purelane_bench.models import pinned
    from purelane_bench.pipeline import embedding

    seen: dict[str, object] = {}

    def fake(repo_id: str, revision: str, **kw: object) -> str:
        seen.update(kw, repo_id=repo_id, revision=revision)
        return "encoder"

    monkeypatch.setattr(embedding, "HFEncoder", fake)
    assert embedding.encoder_for("BAAI/bge-small-en-v1.5") == "encoder"
    assert seen["revision"] == pinned("BAAI/bge-small-en-v1.5").revision
    assert seen["pooling"] == "cls"


def test_hf_encoder_device_is_chosen_recorded_and_overridable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    torch = pytest.importorskip("torch")
    enc = HFEncoder(TINY, REVISION, pooling="mean")
    assert enc.device == ("cuda" if torch.cuda.is_available() else "cpu")
    assert enc.spec()["device"] == enc.device
    monkeypatch.setenv("PURELANE_DEVICE", "cpu")
    assert HFEncoder(TINY, REVISION, pooling="mean").device == "cpu"
    explicit = HFEncoder(TINY, REVISION, pooling="mean", device="cpu")
    assert next(explicit.model.parameters()).device.type == "cpu"
