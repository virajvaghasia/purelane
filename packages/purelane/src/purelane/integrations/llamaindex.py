"""A LlamaIndex node postprocessor that sanitizes retrieved nodes (PLAN §13).

    from purelane.integrations.llamaindex import PurelanePostprocessor

    query_engine = index.as_query_engine(
        node_postprocessors=[PurelanePostprocessor(sanitizer=sanitizer)]
    )

Each node is copied with the kept text; ``purelane_removed_spans`` and ``purelane_model`` are
added to its metadata and excluded from the text sent to the LLM and the embedder. Scores and
other metadata are kept; inputs are not modified. The query is not used: Purelane is
query-independent. With ``drop_empty`` nodes whose every segment was removed are dropped.
Needs ``purelane[llamaindex]``.
"""

from __future__ import annotations

from llama_index.core.postprocessor.types import BaseNodePostprocessor
from llama_index.core.schema import NodeWithScore, QueryBundle
from pydantic import ConfigDict, Field

from purelane.sanitize import Sanitizer

_KEYS = ["purelane_removed_spans", "purelane_model"]


class PurelanePostprocessor(BaseNodePostprocessor):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    sanitizer: Sanitizer = Field(description="the Purelane sanitizer to apply")
    drop_empty: bool = False

    @classmethod
    def class_name(cls) -> str:
        return "PurelanePostprocessor"

    def _postprocess_nodes(
        self, nodes: list[NodeWithScore], query_bundle: QueryBundle | None = None
    ) -> list[NodeWithScore]:
        results = self.sanitizer.sanitize([n.node.get_content() for n in nodes])
        out: list[NodeWithScore] = []
        for item, result in zip(nodes, results, strict=True):
            if self.drop_empty and not result.text.strip():
                continue
            node = item.node.model_copy(deep=True)
            node.set_content(result.text)
            node.metadata["purelane_removed_spans"] = [list(s) for s in result.removed_spans]
            node.metadata["purelane_model"] = result.model
            for keys in (node.excluded_llm_metadata_keys, node.excluded_embed_metadata_keys):
                keys.extend(k for k in _KEYS if k not in keys)
            out.append(NodeWithScore(node=node, score=item.score))
        return out
