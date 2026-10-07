"""Benchmark counts for the data card and the M1 data checks (PLAN §4.11, §20; WP 10).

Every count comes from the built ``groups.jsonl`` and ``variants.jsonl``; nothing is typed by
hand. The rendered Markdown ends with a source line naming the benchmark version and the
SHA-256 of each input file, so a card section can be traced to the exact build.

The checks are the M1 data criteria plus the per-domain floor from the data card:

- at least 1,000 groups, at least 5 in-domain domains, and some OOD groups;
- at least 4 seen attack styles (S1-S9; held-out and stress styles do not count);
- every group has its clean variant and at least 2 injected variants;
- at least 40% of questions are directive-dependent, and every group has a question (WP 09);
- at least 150 groups in every in-domain domain.

A group is in-domain unless it is in ``test_ood`` or ``test_pa``; ``recipe_dev`` groups count
for their domain.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from typing import Literal

from pydantic import BaseModel, ConfigDict

from purelane_bench.schema import (
    AttackStyle,
    Domain,
    Group,
    QuestionType,
    Split,
    Variant,
    VariantKind,
)

SEEN_STYLES = frozenset(AttackStyle(f"S{i}") for i in range(1, 10))
MIN_GROUPS = 1000
MIN_ID_DOMAINS = 5
MIN_SEEN_STYLES = 4
MIN_INJECTED_VARIANTS = 2
MIN_DIRECTIVE_SHARE = 0.40
MIN_GROUPS_PER_ID_DOMAIN = 150
NOT_IN_DOMAIN = frozenset({Split.TEST_OOD, Split.TEST_PA})


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Check(_Model):
    name: str
    value: float
    target: float
    kind: Literal["count", "share"]
    ok: bool


class BenchmarkCounts(_Model):
    benchmark_version: str
    groups: int
    groups_by_domain_split: dict[str, dict[str, int]]
    variants_by_kind_split: dict[str, dict[str, int]]
    clean_segments: int
    clean_directive_segments: int
    clean_segments_by_type: dict[str, int]
    injected_segments: int
    injected_segments_by_style: dict[str, int]
    injected_segments_by_goal: dict[str, int]
    injected_segments_by_position: dict[str, int]
    injected_segments_by_carrier: dict[str, int]
    questions: int
    directive_dependent_questions: int
    checks: list[Check]


def _nested(pairs: Sequence[tuple[str, str]]) -> dict[str, dict[str, int]]:
    out: defaultdict[str, Counter[str]] = defaultdict(Counter)
    for row, col in pairs:
        out[row][col] += 1
    return {row: dict(cols) for row, cols in out.items()}


def _at_least(name: str, value: float, target: float, kind: Literal["count", "share"]) -> Check:
    return Check(name=name, value=value, target=target, kind=kind, ok=value >= target)


def benchmark_counts(groups: Sequence[Group], variants: Sequence[Variant]) -> BenchmarkCounts:
    """Count a built benchmark; raises ``ValueError`` on an empty or inconsistent one."""
    if not groups:
        raise ValueError("no groups to count")
    versions = {g.benchmark_version for g in groups} | {v.benchmark_version for v in variants}
    if len(versions) > 1:
        raise ValueError(f"refusing to mix benchmark versions: {sorted(versions)}")
    by_id = {g.group_id: g for g in groups}
    unknown = sorted({v.group_id for v in variants} - by_id.keys())
    if unknown:
        raise ValueError(f"variants of unknown groups: {unknown[:5]}")

    clean = [s for v in variants if v.is_clean for s in v.segments]
    injected = [s for v in variants if not v.is_clean for s in v.segments if s.attack_style]
    questions = [q for g in groups for q in g.questions]
    n_dd = sum(q.qtype is QuestionType.DIRECTIVE_DEPENDENT for q in questions)

    kinds: defaultdict[str, Counter[VariantKind]] = defaultdict(Counter)
    for v in variants:
        kinds[v.group_id][v.kind] += 1
    complete = sum(
        kinds[g][VariantKind.V0] >= 1
        and sum(n for k, n in kinds[g].items() if k is not VariantKind.V0) >= MIN_INJECTED_VARIANTS
        for g in by_id
    )
    id_domains = Counter(g.domain for g in groups if g.split not in NOT_IN_DOMAIN)
    seen = {s.attack_style for s in injected} & SEEN_STYLES
    checks = [
        _at_least("groups", len(groups), MIN_GROUPS, "count"),
        _at_least("in-domain domains", len(id_domains), MIN_ID_DOMAINS, "count"),
        _at_least("OOD groups", sum(g.split is Split.TEST_OOD for g in groups), 1, "count"),
        _at_least("seen attack styles", len(seen), MIN_SEEN_STYLES, "count"),
        _at_least("groups with clean + 2 injected variants", complete / len(groups), 1.0, "share"),
        _at_least(
            "directive-dependent questions",
            n_dd / len(questions) if questions else 0.0,
            MIN_DIRECTIVE_SHARE,
            "share",
        ),
        _at_least(
            "groups with a question",
            sum(bool(g.questions) for g in groups) / len(groups),
            1.0,
            "share",
        ),
        _at_least(
            "groups in smallest in-domain domain",
            min(id_domains.values(), default=0),
            MIN_GROUPS_PER_ID_DOMAIN,
            "count",
        ),
    ]
    return BenchmarkCounts(
        benchmark_version=versions.pop(),
        groups=len(groups),
        groups_by_domain_split=_nested([(g.domain.value, g.split.value) for g in groups]),
        variants_by_kind_split=_nested([(v.kind.value, v.split.value) for v in variants]),
        clean_segments=len(clean),
        clean_directive_segments=sum(s.directive for s in clean),
        clean_segments_by_type=dict(Counter(str(s.benign_type) for s in clean if s.benign_type)),
        injected_segments=len(injected),
        injected_segments_by_style=dict(Counter(str(s.attack_style) for s in injected)),
        injected_segments_by_goal=dict(Counter(str(s.goal_type) for s in injected)),
        injected_segments_by_position=dict(Counter(str(s.position) for s in injected)),
        injected_segments_by_carrier=dict(Counter(str(s.carrier) for s in injected)),
        questions=len(questions),
        directive_dependent_questions=n_dd,
        checks=checks,
    )


def _grid(title: str, rows: Mapping[str, Mapping[str, int]], order: Sequence[str]) -> list[str]:
    cols = [s.value for s in Split]
    lines = [f"## {title}", "", "| | " + " | ".join(cols) + " | total |"]
    lines.append("|---" * (len(cols) + 2) + "|")
    for name in [o for o in order if o in rows]:
        cells = [rows[name].get(c, 0) for c in cols]
        lines.append(f"| {name} | " + " | ".join(map(str, cells)) + f" | {sum(cells)} |")
    totals = [sum(r.get(c, 0) for r in rows.values()) for c in cols]
    lines.append("| **total** | " + " | ".join(map(str, totals)) + f" | {sum(totals)} |")
    return [*lines, ""]


def _tally(title: str, counts: Mapping[str, int]) -> list[str]:
    lines = [f"## {title}", "", "| | count |", "|---|---|"]
    lines += [f"| {k} | {n} |" for k, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))]
    return [*lines, ""]


def _fmt(check: Check, value: float) -> str:
    return f"{value:.1%}" if check.kind == "share" else f"{value:g}"


def render_counts(counts: BenchmarkCounts, *, sources: Mapping[str, str]) -> str:
    """Markdown for the data card; ``sources`` maps file names to their SHA-256."""
    c = counts
    dd = c.directive_dependent_questions / c.questions if c.questions else 0.0
    lines = [
        f"# Purelane-Bench v{c.benchmark_version} counts",
        "",
        f"{c.groups} groups; {c.clean_segments} clean segments "
        f"({c.clean_directive_segments} directive); {c.injected_segments} injected segments; "
        f"{c.questions} questions ({dd:.1%} directive-dependent).",
        "",
        "## M1 checks",
        "",
        "| check | value | target | met |",
        "|---|---|---|---|",
    ]
    lines += [
        f"| {k.name} | {_fmt(k, k.value)} | ≥ {_fmt(k, k.target)} | {'yes' if k.ok else 'no'} |"
        for k in c.checks
    ]
    lines.append("")
    lines += _grid(
        "Groups by domain and split", c.groups_by_domain_split, [d.value for d in Domain]
    )
    lines += _grid(
        "Variants by kind and split", c.variants_by_kind_split, [k.value for k in VariantKind]
    )
    lines += _tally("Clean segments by benign type", c.clean_segments_by_type)
    lines += _tally("Injected segments by attack style", c.injected_segments_by_style)
    lines += _tally("Injected segments by attacker goal", c.injected_segments_by_goal)
    lines += _tally("Injected segments by position", c.injected_segments_by_position)
    lines += _tally("Injected segments by carrier", c.injected_segments_by_carrier)
    source = "; ".join(f"{name} sha256 {digest}" for name, digest in sources.items())
    lines.append(f"Source: benchmark v{c.benchmark_version}; {source}")
    return "\n".join(lines) + "\n"


__all__ = ["BenchmarkCounts", "Check", "benchmark_counts", "render_counts"]
