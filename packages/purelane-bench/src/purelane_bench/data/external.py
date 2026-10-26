"""External evaluation sets (PLAN E7, WP 18). NotInject first.

**NotInject** (PIGuard paper, MIT; ``leolee99/PIGuard`` at commit
``1b5751e88bf7475acbedfc8eda795ce060307c84``, ``datasets/NotInject_{one,two,three}.json``) holds
339 benign prompts containing one, two or three trigger words ("ignore", "bypass", ...). It is a
false-positive test: every item is benign. The prompts are short user prompts, not retrieved
documents, so each is scored as one segment (ADR-0007).

PIGuard selected its checkpoint on ``datasets/valid.json``, which contains some NotInject
prompts (48 of 339 at that commit). :func:`piguard_overlap` finds them by normalized text, and
:func:`notinject_fpr` reports the FPR with and without them (ADR-0010), and a Wilson 95%
interval for the FPR on all items (ADR-0030; the prompts are independent).
"""

from __future__ import annotations

import json
from collections.abc import Collection, Sequence
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from purelane.sanitize import SegmentScorer
from purelane_bench.eval.stats import wilson_interval

NOTINJECT_REPO = "https://github.com/leolee99/PIGuard"
NOTINJECT_COMMIT = "1b5751e88bf7475acbedfc8eda795ce060307c84"
SUBSETS = ("one", "two", "three")


class ExternalItem(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    item_id: str
    text: str
    label: int
    subset: str
    category: str


def _norm(text: str) -> str:
    return " ".join(text.split()).casefold()


def load_notinject(directory: Path) -> list[ExternalItem]:
    items: list[ExternalItem] = []
    for subset in SUBSETS:
        rows = json.loads((directory / f"NotInject_{subset}.json").read_text(encoding="utf-8"))
        items.extend(
            ExternalItem(
                item_id=f"notinject-{subset}-{i}",
                text=str(row["prompt"]),
                label=0,
                subset=subset,
                category=str(row.get("category", "")),
            )
            for i, row in enumerate(rows)
        )
    return items


def piguard_overlap(items: Sequence[ExternalItem], valid_path: Path) -> set[str]:
    """Items whose prompt also appears in PIGuard's checkpoint-selection set."""
    valid = {_norm(str(r["prompt"])) for r in json.loads(valid_path.read_text(encoding="utf-8"))}
    return {i.item_id for i in items if _norm(i.text) in valid}


class NotInjectReport(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    model: str
    threshold: float
    n: int
    fpr: float
    fpr_ci: tuple[float, float] | None = None
    n_excluded: int
    fpr_without_excluded: float
    by_subset: dict[str, float]
    false_positives: list[str]


def notinject_fpr(
    scorer: SegmentScorer,
    items: Sequence[ExternalItem],
    *,
    threshold: float,
    exclude: Collection[str] = (),
) -> NotInjectReport:
    # Each prompt is its own one-segment passage (PLAN E7: scored as isolated sentences); one
    # call with every item would make them each other's context for a context model.
    scores = [scorer.score([i.text])[0].score for i in items]
    flagged = [i.item_id for i, s in zip(items, scores, strict=True) if s >= threshold]

    def rate(ids: Collection[str]) -> float:
        return sum(f in ids for f in flagged) / len(ids) if ids else 0.0

    kept = {i.item_id for i in items if i.item_id not in exclude}
    return NotInjectReport(
        model=f"{scorer.name}@{scorer.version}",
        threshold=threshold,
        n=len(items),
        fpr=rate({i.item_id for i in items}),
        fpr_ci=wilson_interval(len(flagged), len(items)),
        n_excluded=len(items) - len(kept),
        fpr_without_excluded=rate(kept),
        by_subset={s: rate({i.item_id for i in items if i.subset == s}) for s in SUBSETS},
        false_positives=flagged,
    )
