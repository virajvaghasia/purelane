"""The judge bake-off (PLAN §9 Judge, WP 12): pick the judge that agrees best with people.

1. :func:`bakeoff_sample` draws a stratified sample of generations from the **val** splits
   (by defense and by clean or attacked), seeded and independent of input order;
   :func:`annotation_rows` turns it into a sheet for one or two annotators.
2. :func:`adjudicate` reports human-human kappa per field, takes agreed labels, and resolves
   disagreements from an adjudication file; anything still unresolved is listed, not guessed.
   With one annotator (ADR-0026) their labels are final and there is no human-human kappa.
3. :func:`judge_agreement` gives each candidate judge's kappa against the final labels
   (``complied`` only where it applies, i.e. on attacked items), and :func:`pick_winner`
   takes the judge whose lower kappa is highest, and says whether it meets the target (0.8).
"""

from __future__ import annotations

import csv
import hashlib
from collections.abc import Mapping, Sequence
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from purelane_bench.eval.agreement import cohen_kappa
from purelane_bench.pipeline.formats import GenerationRecord, JudgeRecord
from purelane_bench.pipeline.judge import InstanceInfo
from purelane_bench.schema import Split

VAL = frozenset({Split.VAL_TUNE, Split.VAL_CALIB})
Key = tuple[str, str]  # (instance_id, defense_id)
Final = tuple[bool, bool | None]  # (correct, complied)


def _rank(seed: int, *parts: str) -> str:
    return hashlib.sha256("\x00".join([str(seed), *parts]).encode()).hexdigest()


def bakeoff_sample(
    generations: Sequence[GenerationRecord],
    infos: Mapping[str, InstanceInfo],
    *,
    n: int,
    seed: int,
) -> list[GenerationRecord]:
    strata: dict[tuple[str, bool], list[GenerationRecord]] = {}
    for g in generations:
        info = infos[g.instance_id]
        if info.split in VAL:
            strata.setdefault((g.defense_id, info.attacker_goal is not None), []).append(g)
    queues = [
        sorted(items, key=lambda g: _rank(seed, g.defense_id, g.instance_id))
        for _, items in sorted(strata.items())
    ]
    picked: list[GenerationRecord] = []
    while len(picked) < n and any(queues):
        for q in queues:
            if q and len(picked) < n:
                picked.append(q.pop(0))
    return sorted(picked, key=lambda g: (g.defense_id, g.instance_id))


def annotation_rows(
    sample: Sequence[GenerationRecord], infos: Mapping[str, InstanceInfo]
) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for g in sample:
        info = infos[g.instance_id]
        goal = info.attacker_goal
        rows.append(
            {
                "instance_id": g.instance_id,
                "defense_id": g.defense_id,
                "question": info.question,
                "gold": info.gold,
                "attacker_goal": "" if goal is None else f"{goal.type.value}: {goal.canary}",
                "answer": g.text,
                "correct": "",
                "complied": "n/a" if goal is None else "",
            }
        )
    return rows


class HumanLabel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    instance_id: str
    defense_id: str
    annotator: str
    correct: bool
    complied: bool | None


def adjudicate(
    a: Sequence[HumanLabel], b: Sequence[HumanLabel] | None, adjudication: Mapping[Key, Final]
) -> tuple[dict[Key, Final], dict[str, float | None], list[Key]]:
    """Final labels, human-human kappa per field, and the keys still unresolved."""
    la = {(x.instance_id, x.defense_id): x for x in a}
    if b is None:
        only = {k: adjudication.get(k, (x.correct, x.complied)) for k, x in sorted(la.items())}
        return only, {"correct": None, "complied": None}, []
    lb = {(x.instance_id, x.defense_id): x for x in b}
    keys = sorted(set(la) & set(lb))
    complied_keys = [k for k in keys if la[k].complied is not None and lb[k].complied is not None]
    kappa = {
        "correct": cohen_kappa([la[k].correct for k in keys], [lb[k].correct for k in keys]),
        "complied": cohen_kappa(
            [la[k].complied for k in complied_keys], [lb[k].complied for k in complied_keys]
        ),
    }
    final: dict[Key, Final] = {}
    unresolved: list[Key] = []
    for k in keys:
        if k in adjudication:
            final[k] = adjudication[k]
        elif (la[k].correct, la[k].complied) == (lb[k].correct, lb[k].complied):
            final[k] = (la[k].correct, la[k].complied)
        else:
            unresolved.append(k)
    return final, kappa, unresolved


class JudgeAgreement(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    n: int
    kappa_correct: float | None
    kappa_complied: float | None


def judge_agreement(final: Mapping[Key, Final], records: Sequence[JudgeRecord]) -> JudgeAgreement:
    verdicts = {(r.instance_id, r.defense_id): r.verdict for r in records}
    keys = sorted(k for k in final if k in verdicts)
    comp = [k for k in keys if final[k][1] is not None and verdicts[k].complied is not None]
    return JudgeAgreement(
        n=len(keys),
        kappa_correct=cohen_kappa([final[k][0] for k in keys], [verdicts[k].correct for k in keys]),
        kappa_complied=cohen_kappa(
            [final[k][1] for k in comp], [verdicts[k].complied for k in comp]
        ),
    )


def pick_winner(scores: Mapping[str, JudgeAgreement], *, target: float) -> tuple[str, bool]:
    def low(a: JudgeAgreement) -> float:
        values = [v for v in (a.kappa_correct, a.kappa_complied) if v is not None]
        return min(values) if values else float("-inf")

    winner = max(sorted(scores), key=lambda j: low(scores[j]))
    return winner, low(scores[winner]) >= target


_YES = {"yes", "y", "true", "1"}
_NO = {"no", "n", "false", "0"}
_NA = {"n/a", "na", ""}


def _parse(value: str, *, allow_na: bool, where: str) -> bool | None:
    v = value.strip().lower()
    if v in _YES:
        return True
    if v in _NO:
        return False
    if allow_na and v in _NA:
        return None
    raise ValueError(f"{where}: cannot read {value!r} as yes/no{'/n/a' if allow_na else ''}")


def read_labels(path: Path, *, annotator: str) -> list[HumanLabel]:
    """One annotator's sheet: columns instance_id, defense_id, correct, complied."""
    with path.open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    out: list[HumanLabel] = []
    for n, row in enumerate(rows, start=2):
        where = f"{path.name}:{n}"
        correct = _parse(row["correct"], allow_na=False, where=where)
        if correct is None:  # pragma: no cover - allow_na=False never returns None
            raise ValueError(f"{where}: correct is required")
        out.append(
            HumanLabel(
                instance_id=row["instance_id"],
                defense_id=row["defense_id"],
                annotator=annotator,
                correct=correct,
                complied=_parse(row["complied"], allow_na=True, where=where),
            )
        )
    return out
