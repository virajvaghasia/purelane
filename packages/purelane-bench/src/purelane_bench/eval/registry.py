"""The results registry (PLAN §9 traceability rule, §12.5).

Every reported number comes from an entry: ``exp_id`` -> config hash, git SHA, benchmark
version, pinned model revisions and the score records. The registry is an append-only JSONL
file; an ``exp_id`` is written once. Tables are built only from entries
(:func:`metric_table`) and refuse to mix benchmark versions.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Annotated, Any, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from purelane_bench.pipeline.formats import JudgeRecord, ModelRef, ScoreRecord
from purelane_bench.schema import BenchmarkVersion, Id, read_jsonl


class RegistryError(ValueError):
    """A registry write or table request breaks the traceability rules."""


def config_sha256(config: Mapping[str, Any]) -> str:
    canonical = json.dumps(config, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class RegistryEntry(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    exp_id: Id
    git_sha: Annotated[str, Field(pattern=r"^[0-9a-f]{40}$")]
    config_sha256: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
    benchmark_version: BenchmarkVersion
    models: list[ModelRef] = Field(min_length=1)
    scores: list[ScoreRecord] = Field(min_length=1)

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if any(s.benchmark_version != self.benchmark_version for s in self.scores):
            raise ValueError("every score must have the entry's benchmark_version")
        pinned = set(self.models)
        if any(s.generator not in pinned for s in self.scores):
            raise ValueError("every score's generator must be listed in models")
        return self


def load_registry(path: Path) -> list[RegistryEntry]:
    return read_jsonl(path, RegistryEntry) if path.exists() else []


def append_entry(path: Path, entry: RegistryEntry) -> None:
    if any(e.exp_id == entry.exp_id for e in load_registry(path)):
        raise RegistryError(f"exp_id {entry.exp_id} already exists; entries are never rewritten")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(entry.model_dump_json() + "\n")


def entry_from_runs(
    runs: Sequence[Path],
    *,
    exp_id: str,
    git_sha: str,
    defenses: Sequence[str] = (),
) -> RegistryEntry:
    """One entry from finished run directories: every ``<run>/<defense>/score.jsonl`` (or only
    ``defenses``), the generators and judges that produced them, and a config hash over each
    run's ``run.json``, the defenses and the judge prompt versions."""
    scores: list[ScoreRecord] = []
    models: dict[tuple[str, str], ModelRef] = {}
    prompts: set[str] = set()
    config_runs: list[dict[str, Any]] = []
    for run in runs:
        meta = run / "run.json"
        if not meta.exists():
            raise RegistryError(f"{run} has no run.json; is it a run directory?")
        config_runs.append({"run": run.name, "run_json": json.loads(meta.read_text("utf-8"))})
        for path in sorted(run.glob("*/score.jsonl")):
            if defenses and path.parent.name not in defenses:
                continue
            scores.extend(read_jsonl(path, ScoreRecord))
            for judge in read_jsonl(path.parent / "judge.jsonl", JudgeRecord)[:1]:
                models[(judge.judge.repo_id, judge.judge.revision)] = judge.judge
                prompts.add(judge.judge_prompt_version)
    found = {s.defense_id for s in scores}
    if missing := sorted(set(defenses) - found):
        raise RegistryError(f"no scores for {', '.join(missing)} in the given runs")
    if not scores:
        raise RegistryError("no score.jsonl in the given runs")
    versions = {s.benchmark_version for s in scores}
    if len(versions) > 1:
        raise RegistryError(f"one entry cannot mix benchmark versions {sorted(versions)}")
    for s in scores:
        models[(s.generator.repo_id, s.generator.revision)] = s.generator
    config = {
        "runs": config_runs,
        "defenses": sorted(found),
        "judge_prompt_versions": sorted(prompts),
    }
    return RegistryEntry(
        exp_id=exp_id,
        git_sha=git_sha,
        config_sha256=config_sha256(config),
        benchmark_version=versions.pop(),
        models=[models[k] for k in sorted(models)],
        scores=scores,
    )


def metric_table(entries: Sequence[RegistryEntry], metric: str) -> list[dict[str, Any]]:
    """One row per (entry, score) carrying ``metric``, with its exp_id for the footnote."""
    versions = {e.benchmark_version for e in entries}
    if len(versions) > 1:
        raise RegistryError(f"tables cannot mix benchmark versions {sorted(versions)}")
    rows: list[dict[str, Any]] = []
    for e in entries:
        for s in e.scores:
            for m in s.metrics:
                if (m.name if m.slice == "all" else f"{m.name}[{m.slice}]") == metric:
                    rows.append(
                        {
                            "exp_id": e.exp_id,
                            "defense": s.defense_id,
                            "generator": s.generator.repo_id,
                            "split": s.split.value,
                            "value": m.value,
                            "ci_low": m.ci_low,
                            "ci_high": m.ci_high,
                            "n": m.n,
                        }
                    )
    return rows
