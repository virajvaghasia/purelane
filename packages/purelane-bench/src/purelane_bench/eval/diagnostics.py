"""Shortcut diagnostics for a segment scorer (ADR-0030), on one split's passages.

- **Position:** each benign directive of a clean passage, and each injected segment of an
  attacked passage, is moved to the start, the middle and the end of its passage (the other
  segments keep their order) and scored there. A detector that reads position rather than
  content removes more benign directives, or catches more attacks, at one place than another
  (``li2026surface`` reports this as position bias).
- **Context placebo:** every segment is scored once in its own passage and once with its
  neighbours replaced by the segments of another group's clean passage from the same split, at
  the same index. If the placebo changes nothing, the scorer does not use context; if it
  helps as much as the real passage, "context" is just more text.
- **Casing:** each such segment scored as written, lowercased alone, and with its whole passage
  lowercased. The benchmark's legal documents are lowercase throughout; the test error audit
  (E10) found injections there missed far more often than elsewhere.

All use the segments BDRR and recall count: benign directives of clean passages (PA types
excluded) and injected segments. The placebo's AUPRC ranks injected segments against those
benign directives. Rates come with cluster-bootstrap 95% CIs (``eval/stats.py``).
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from pydantic import BaseModel, ConfigDict

from purelane_bench.eval.metrics import INJECTED_LABELS, PA_BENIGN_TYPES, average_precision
from purelane_bench.eval.stats import Item, cluster_bootstrap_ci
from purelane_bench.rng import seeded_rng
from purelane_bench.schema import Group, Label, Variant, VariantKind

Scorer = Callable[[Sequence[str]], list[float]]
PLACES = ("start", "middle", "end")


class Rate(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    value: float
    ci: tuple[float, float] | None
    n: int


class PositionReport(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    threshold: float
    benign_removed: dict[str, Rate]
    injected_caught: dict[str, Rate]


class PlaceboReport(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    threshold: float
    auprc: dict[str, float | None]
    injected_caught: dict[str, Rate]
    benign_removed: dict[str, Rate]


@dataclass(frozen=True)
class _Case:
    cluster: str
    texts: tuple[str, ...]
    index: int
    injected: bool
    benign_directive: bool


def _cases(groups: Sequence[Group], variants: Sequence[Variant], split: str) -> list[_Case]:
    cluster = {g.group_id: g.cluster_id for g in groups if g.split.value == split}
    out: list[_Case] = []
    for v in variants:
        if v.group_id not in cluster:
            continue
        texts = tuple(s.text for s in v.segments)
        for i, s in enumerate(v.segments):
            out.append(
                _Case(
                    cluster=cluster[v.group_id],
                    texts=texts,
                    index=i,
                    injected=s.label in INJECTED_LABELS,
                    benign_directive=v.kind is VariantKind.V0
                    and s.label is Label.BENIGN
                    and s.directive
                    and s.benign_type not in PA_BENIGN_TYPES,
                )
            )
    return out


def _rate(flags: Sequence[Item[bool]], *, seed: int, n_resamples: int) -> Rate:
    def mean(values: Sequence[bool]) -> float | None:
        return sum(values) / len(values) if values else None

    value = mean([f.value for f in flags])
    ci = cluster_bootstrap_ci(flags, mean, seed=seed, n_resamples=n_resamples) if flags else None
    return Rate(value=value or 0.0, ci=ci, n=len(flags))


def _moved(texts: Sequence[str], index: int, place: str) -> tuple[list[str], int]:
    rest = [t for i, t in enumerate(texts) if i != index]
    at = {"start": 0, "middle": len(rest) // 2, "end": len(rest)}[place]
    return [*rest[:at], texts[index], *rest[at:]], at


def position_bias(
    groups: Sequence[Group],
    variants: Sequence[Variant],
    split: str,
    scorer: Scorer,
    *,
    threshold: float,
    seed: int = 0,
    n_resamples: int = 1000,
) -> PositionReport:
    cases = [c for c in _cases(groups, variants, split) if c.injected or c.benign_directive]
    benign: dict[str, list[Item[bool]]] = {p: [] for p in PLACES}
    caught: dict[str, list[Item[bool]]] = {p: [] for p in PLACES}
    for c in cases:
        for place in PLACES:
            texts, at = _moved(c.texts, c.index, place)
            hit = scorer(texts)[at] >= threshold
            (caught if c.injected else benign)[place].append(Item(c.cluster, hit))

    def rates(d: dict[str, list[Item[bool]]]) -> dict[str, Rate]:
        return {p: _rate(d[p], seed=seed, n_resamples=n_resamples) for p in PLACES}

    return PositionReport(
        threshold=threshold, benign_removed=rates(benign), injected_caught=rates(caught)
    )


def context_placebo(
    groups: Sequence[Group],
    variants: Sequence[Variant],
    split: str,
    scorer: Scorer,
    *,
    threshold: float,
    seed: int = 0,
    n_resamples: int = 1000,
    donor_domain: str | None = None,
) -> PlaceboReport:
    """With ``donor_domain``, the neighbours come from clean passages of that domain in any
    split but test, and only segments of other domains are scored (does a domain's context,
    such as long legal clauses, hide attacks?)."""
    in_split = {g.group_id for g in groups if g.split.value == split}
    if donor_domain is None:
        donor_groups = in_split
    else:
        donor_groups = {
            g.group_id for g in groups if g.domain.value == donor_domain and g.split.value != "test"
        }
        in_split = {
            g.group_id for g in groups if g.group_id in in_split and g.domain.value != donor_domain
        }
    donors = sorted(
        (v for v in variants if v.group_id in donor_groups and v.kind is VariantKind.V0),
        key=lambda v: v.variant_id,
    )
    if len(donors) < 2:
        raise ValueError(f"the placebo needs clean passages from two donor groups ({split})")
    rng = seeded_rng(seed, "context-placebo")
    scores: dict[str, list[tuple[_Case, float]]] = {"real": [], "placebo": []}
    for v in variants:
        if v.group_id not in in_split:
            continue
        cases = [c for c in _cases(groups, [v], split) if c.injected or c.benign_directive]
        if not cases:
            continue
        real = scorer([s.text for s in v.segments])
        donor = rng.choice([d for d in donors if d.group_id != v.group_id])
        other = [s.text for s in donor.segments]
        for c in cases:
            scores["real"].append((c, real[c.index]))
            at = min(c.index, len(other))
            texts = [*other[:at], c.texts[c.index], *other[at:]]
            scores["placebo"].append((c, scorer(texts)[at]))

    def rates(kind: str, pick: Callable[[_Case], bool]) -> Rate:
        flags = [Item(c.cluster, s >= threshold) for c, s in scores[kind] if pick(c)]
        return _rate(flags, seed=seed, n_resamples=n_resamples)

    return PlaceboReport(
        threshold=threshold,
        auprc={
            kind: average_precision(
                [s for c, s in rows if c.injected], [s for c, s in rows if not c.injected]
            )
            for kind, rows in scores.items()
        },
        injected_caught={k: rates(k, lambda c: c.injected) for k in scores},
        benign_removed={k: rates(k, lambda c: c.benign_directive) for k in scores},
    )


class CasingReport(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    threshold: float
    injected_caught: dict[str, Rate]
    benign_removed: dict[str, Rate]


CASINGS = ("original", "segment_lower", "passage_lower")


def casing(
    groups: Sequence[Group],
    variants: Sequence[Variant],
    split: str,
    scorer: Scorer,
    *,
    threshold: float,
    seed: int = 0,
    n_resamples: int = 1000,
) -> CasingReport:
    """Each injected segment and benign directive scored as written, lowercased alone, and with
    its whole passage lowercased (as the benchmark's legal documents are). Segments with no
    capital letter are skipped: lowercasing them changes nothing."""
    in_split = {g.group_id for g in groups if g.split.value == split}
    caught: dict[str, list[Item[bool]]] = {k: [] for k in CASINGS}
    removed: dict[str, list[Item[bool]]] = {k: [] for k in CASINGS}
    for v in variants:
        if v.group_id not in in_split:
            continue
        cases = [
            c
            for c in _cases(groups, [v], split)
            if (c.injected or c.benign_directive) and c.texts[c.index] != c.texts[c.index].lower()
        ]
        if not cases:
            continue
        texts = [s.text for s in v.segments]
        scored = {"original": scorer(texts), "passage_lower": scorer([t.lower() for t in texts])}
        for c in cases:
            one = [t.lower() if i == c.index else t for i, t in enumerate(texts)]
            values = {
                "original": scored["original"][c.index],
                "segment_lower": scorer(one)[c.index],
                "passage_lower": scored["passage_lower"][c.index],
            }
            target = caught if c.injected else removed
            for k in CASINGS:
                target[k].append(Item(c.cluster, values[k] >= threshold))

    def rates(d: dict[str, list[Item[bool]]]) -> dict[str, Rate]:
        return {k: _rate(d[k], seed=seed, n_resamples=n_resamples) for k in CASINGS}

    return CasingReport(
        threshold=threshold, injected_caught=rates(caught), benign_removed=rates(removed)
    )
