"""A LangChain document transformer that sanitizes retrieved documents (PLAN §13).

    from purelane import Sanitizer
    from purelane.integrations.langchain import PurelaneTransformer

    clean_docs = PurelaneTransformer(Sanitizer.from_pretrained(...)).transform_documents(docs)

Each output document carries the kept text and, under ``metadata["purelane"]``, the removed
character spans, the model and the mode. Inputs are not modified. With ``drop_empty`` a
document whose every segment was removed is left out. Needs ``purelane[langchain]``.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from langchain_core.documents import BaseDocumentTransformer, Document

from purelane.sanitize import Sanitizer


class PurelaneTransformer(BaseDocumentTransformer):
    def __init__(self, sanitizer: Sanitizer, *, drop_empty: bool = False) -> None:
        self.sanitizer = sanitizer
        self.drop_empty = drop_empty

    def transform_documents(
        self, documents: Sequence[Document], **kwargs: Any
    ) -> Sequence[Document]:
        results = self.sanitizer.sanitize([d.page_content for d in documents])
        out: list[Document] = []
        for doc, result in zip(documents, results, strict=True):
            if self.drop_empty and not result.text.strip():
                continue
            meta = {
                "removed_spans": [list(s) for s in result.removed_spans],
                "model": result.model,
                "mode": result.mode,
            }
            out.append(
                Document(page_content=result.text, metadata={**doc.metadata, "purelane": meta})
            )
        return out
