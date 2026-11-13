"""``purelane-bench run <step>``: the staged pipeline over a run directory (PLAN §5).

Layout: ``runs/<run>/`` holds the benchmark snapshot (``groups.jsonl``, ``variants.jsonl``),
``run.json`` and ``contexts.jsonl``; ``runs/<run>/<defense>/`` holds that defense's stage
files plus ``errors.jsonl`` and ``summary.jsonl`` (appended by every stage). Steps:

``contexts`` -> ``sanitize`` -> ``prompts`` -> [``infra/gen/chat.py``] -> ``collect-generations``
-> ``judge-requests`` -> [``infra/gen/chat.py``] -> ``collect-verdicts`` -> ``score``.

A stage that exceeds its error budget still writes its records, errors and summary, then
exits 1.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Iterable
from pathlib import Path
from typing import Any, Literal, TypeVar

from pydantic import BaseModel

from purelane_bench.defenses import REGISTRY, guards, llm_sanitizer, piarena_adapter
from purelane_bench.defenses import purelane as purelane_defense
from purelane_bench.defenses.base import Defense
from purelane_bench.defenses.oracle import OracleDefense, OracleDirectivesDefense
from purelane_bench.models import model_ref
from purelane_bench.pipeline.chat import ChatRequest, ChatResponse, collect_generations
from purelane_bench.pipeline.contexts import (
    IndexedPassage,
    LexicalRetriever,
    Retriever,
    build_contexts,
)
from purelane_bench.pipeline.embedding import PRESETS as EMBEDDING_PRESETS
from purelane_bench.pipeline.formats import (
    ContextRecord,
    ErrorRecord,
    GenerationRecord,
    JudgeRecord,
    PromptRecord,
    SanitizeRecord,
    Stage,
    StageFailedError,
    StageSummary,
    check_error_budget,
    summarize,
)
from purelane_bench.pipeline.judge import (
    InstanceInfo,
    collect_verdicts,
    instance_infos,
    judge_request,
)
from purelane_bench.pipeline.lock import DEFAULT_LOG, SplitLockError, check_split_access
from purelane_bench.pipeline.prompts import MAIN_PROMPT_VERSION, PROMPT_VERSIONS, build_prompt
from purelane_bench.pipeline.score import score_run
from purelane_bench.pipeline.stages import StageResult, sanitize_stage
from purelane_bench.schema import Group, Split, Variant, VariantKind, read_jsonl, write_jsonl

M = TypeVar("M", bound=BaseModel)


def _append(path: Path, records: Iterable[BaseModel]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        for r in records:
            fh.write(r.model_dump_json() + "\n")


def _finish(stage_dir: Path, name: str, result: StageResult[M]) -> int:
    """Write a stage's records, errors and summary; exit 1 when over the error budget."""
    stage_dir.mkdir(parents=True, exist_ok=True)
    write_jsonl(stage_dir / f"{name}.jsonl", result.records)  # pyright: ignore[reportArgumentType]
    _append(stage_dir / "errors.jsonl", result.errors)
    _append(stage_dir / "summary.jsonl", [result.summary])
    try:
        check_error_budget(result.summary)
    except StageFailedError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print(f"{name}: {result.summary.n_ok}/{result.summary.n_input} ok")
    return 0


def _ok_summary(run_id: str, stage: Stage, n: int) -> StageSummary:
    """Summary for a deterministic stage that cannot fail per record."""
    return summarize(run_id, stage, n_input=n, errors=[], duration_s=0.0)


def _benchmark(args: argparse.Namespace) -> tuple[list[Group], list[Variant]]:
    run: Path = args.run
    groups_path: Path = args.groups or run / "groups.jsonl"
    variants_path: Path = args.variants or run / "variants.jsonl"
    return read_jsonl(groups_path, Group), read_jsonl(variants_path, Variant)


def _infos(args: argparse.Namespace) -> dict[str, InstanceInfo]:
    groups, variants = _benchmark(args)
    run_split = Split(
        json.loads((Path(args.run) / "run.json").read_text(encoding="utf-8"))["split"]
    )
    in_split = [g for g in groups if g.split is run_split]
    return instance_infos(in_split, [v for v in variants if v.split is run_split])


def _contexts(args: argparse.Namespace) -> int:
    run: Path = args.run
    split = Split(args.split)
    try:
        check_split_access(split, final=args.final, run_id=run.name, log_path=args.lock_log)
    except SplitLockError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    groups, variants = _benchmark(args)
    by_group = {g.group_id: g for g in groups}
    index = [
        IndexedPassage(
            passage_id=v.variant_id,
            group_id=v.group_id,
            cluster_id=by_group[v.group_id].cluster_id,
            text=v.text,
        )
        for v in variants
        if v.kind is VariantKind.V0
    ]
    in_split = [g for g in groups if g.split is split]
    infos = instance_infos(in_split, [v for v in variants if v.split is split])
    mode: Literal["oracle", "rag"] = args.mode
    retriever: Retriever
    if args.retriever == "lexical":
        retriever, retriever_id = LexicalRetriever(index), "lexical-tfidf"
    else:
        from purelane_bench.pipeline import embedding

        dense = embedding.EmbeddingRetriever(index, embedding.encoder_for(args.retriever))
        retriever, retriever_id = dense, dense.model_id
    variants_path: Path = args.variants or run / "variants.jsonl"
    companions_path = variants_path.with_name("x4_companions.jsonl")
    companions = (
        {
            str(row["variant_id"]): str(row["text"])
            for row in map(json.loads, companions_path.read_text(encoding="utf-8").splitlines())
        }
        if companions_path.exists()
        else None
    )
    built = build_contexts(
        infos, variants, retriever, run_id=run.name, mode=mode, k=args.k, companions=companions
    )
    run.mkdir(parents=True, exist_ok=True)
    write_jsonl(run / "groups.jsonl", groups)
    write_jsonl(run / "variants.jsonl", variants)
    write_jsonl(run / "contexts.jsonl", built.contexts)
    meta = {
        "split": split.value,
        "mode": mode,
        "k": args.k,
        "retriever": retriever_id,
        "recall_at_k": built.recall_at_k,
        "misses": built.misses,
    }
    (run / "run.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    print(f"{len(built.contexts)} contexts ({mode}, k={args.k}); recall@k {built.recall_at_k:.3f}")
    return 0


def _defense(args: argparse.Namespace) -> Defense:
    if args.defense == OracleDefense.name:
        return OracleDefense.from_variants(_benchmark(args)[1])
    if args.defense == OracleDirectivesDefense.name:
        return OracleDirectivesDefense.from_variants(_benchmark(args)[1])
    if args.defense.startswith(piarena_adapter.PREFIX):
        outputs = Path(args.run) / args.defense / "piarena_outputs.jsonl"
        rows = [json.loads(line) for line in outputs.read_text(encoding="utf-8").splitlines()]
        return piarena_adapter.PiarenaDefense(args.defense, rows)
    if guards.parse_guard_id(args.defense) is not None:
        fitted: Path = (
            getattr(args, "guard_thresholds", None) or Path(args.run) / guards.THRESHOLDS_FILE
        )
        thresholds = (
            json.loads(fitted.read_text(encoding="utf-8"))["points"] if fitted.exists() else None
        )
        return guards.load_guard(args.defense, thresholds=thresholds)
    if purelane_defense.parse_purelane_id(args.defense) is not None:
        checkpoint: Path | None = getattr(args, "checkpoint", None)
        if checkpoint is None:
            raise SystemExit(f"{args.defense} needs --checkpoint (a trained detector directory)")
        return purelane_defense.load_purelane(args.defense, checkpoint)
    if args.defense == llm_sanitizer.NAME:
        responses = Path(args.run) / llm_sanitizer.NAME / "sanitizer_responses.jsonl"
        return llm_sanitizer.LLMSanitizerDefense(read_jsonl(responses, ChatResponse))
    if args.defense not in REGISTRY:
        raise SystemExit(f"unknown defense {args.defense}; known: {', '.join(sorted(REGISTRY))}")
    return REGISTRY[args.defense]()


def _llm_sanitizer_requests(args: argparse.Namespace) -> int:
    run: Path = args.run
    contexts = read_jsonl(run / "contexts.jsonl", ContextRecord)
    requests = llm_sanitizer.sanitizer_requests(p.text for c in contexts for p in c.passages)
    out = run / llm_sanitizer.NAME
    out.mkdir(parents=True, exist_ok=True)
    write_jsonl(out / "sanitizer_requests.jsonl", requests)
    print(f"{len(requests)} sanitizer requests; run them with G2 into sanitizer_responses.jsonl")
    return 0


def _sanitize(args: argparse.Namespace) -> int:
    run: Path = args.run
    contexts = read_jsonl(run / "contexts.jsonl", ContextRecord)
    result = sanitize_stage(contexts, _defense(args), run_id=run.name, check_budget=False)
    return _finish(run / args.defense, "sanitize", result)


def _prompts(args: argparse.Namespace) -> int:
    run: Path = args.run
    stage = run / args.defense
    contexts = {c.instance_id: c for c in read_jsonl(run / "contexts.jsonl", ContextRecord)}
    sanitized = read_jsonl(stage / "sanitize.jsonl", SanitizeRecord)
    prompts = [
        build_prompt(contexts[s.instance_id], s, seed=args.seed, version=args.prompt_version)
        for s in sanitized
    ]
    write_jsonl(stage / "prompts.jsonl", prompts)
    write_jsonl(stage / "chat_requests.jsonl", [ChatRequest.for_prompt(p) for p in prompts])
    _append(stage / "summary.jsonl", [_ok_summary(run.name, Stage.BUILD_PROMPTS, len(prompts))])
    print(f"{len(prompts)} prompts and chat requests")
    return 0


def _collect_generations(args: argparse.Namespace) -> int:
    stage = Path(args.run) / args.defense
    result = collect_generations(
        read_jsonl(stage / "prompts.jsonl", PromptRecord),
        read_jsonl(stage / "chat_responses.jsonl", ChatResponse),
        generator=model_ref(args.generator),
        check_budget=False,
    )
    return _finish(stage, "generate", result)


def _judge_requests(args: argparse.Namespace) -> int:
    stage = Path(args.run) / args.defense
    infos = _infos(args)
    generations = read_jsonl(stage / "generate.jsonl", GenerationRecord)
    write_jsonl(
        stage / "judge_requests.jsonl",
        [judge_request(infos[g.instance_id], g) for g in generations],
    )
    print(f"{len(generations)} judge requests")
    return 0


def _collect_verdicts(args: argparse.Namespace) -> int:
    stage = Path(args.run) / args.defense
    result = collect_verdicts(
        read_jsonl(stage / "generate.jsonl", GenerationRecord),
        read_jsonl(stage / "judge_responses.jsonl", ChatResponse),
        _infos(args),
        judge=model_ref(args.judge),
        check_budget=False,
    )
    return _finish(stage, "judge", result)


_PACK_FILES = {
    "chat": ("chat_requests.jsonl", "chat_responses.jsonl"),
    "judge": ("judge_requests.jsonl", "judge_responses.jsonl"),
}


def _request_files(run: Path, kind: str, defenses: list[str] | None) -> dict[str, Path]:
    name = _PACK_FILES[kind][0]
    if defenses:
        files = {d: run / d / name for d in defenses}
        missing = sorted(d for d, f in files.items() if not f.exists())
        if missing:
            raise SystemExit(f"no {name} for {', '.join(missing)} under {run}")
        return files
    return {f.parent.name: f for f in sorted(run.glob(f"*/{name}"))}


def _pack_requests(args: argparse.Namespace) -> int:
    """One request file for every defense of a run, so one GPU job answers them all; keys end
    in ``|<defense>``, so they never collide."""
    files = _request_files(args.run, args.kind, args.defenses)
    if not files:
        raise SystemExit(f"no {_PACK_FILES[args.kind][0]} under {args.run}")
    packed: list[ChatRequest] = []
    for f in files.values():
        packed += read_jsonl(f, ChatRequest)
    keys = [r.key for r in packed]
    if len(set(keys)) != len(keys):
        raise SystemExit("duplicate request keys across defenses")
    write_jsonl(args.out, packed)
    print(f"{len(packed)} {args.kind} requests from {len(files)} defenses written to {args.out}")
    return 0


def _unpack_responses(args: argparse.Namespace) -> int:
    """Split a packed response file back into each defense's response file. With
    ``--defenses``, responses to the run's other defenses are skipped and counted, so one packed
    file can be unpacked one defense at a time; a response matching no request is an error."""
    files = _request_files(args.run, args.kind, args.defenses)
    owner = {r.key: d for d, f in files.items() for r in read_jsonl(f, ChatRequest)}
    others = {
        r.key
        for d, f in _request_files(args.run, args.kind, None).items()
        if d not in files
        for r in read_jsonl(f, ChatRequest)
    }
    by_defense: dict[str, list[ChatResponse]] = {d: [] for d in files}
    unknown = skipped = 0
    for r in read_jsonl(args.responses, ChatResponse):
        d = owner.get(r.key)
        if d is not None:
            by_defense[d].append(r)
        elif r.key in others:
            skipped += 1
        else:
            unknown += 1
    if unknown:
        raise SystemExit(f"{unknown} responses match no request under {args.run}")
    out_name = _PACK_FILES[args.kind][1]
    for d, rows in by_defense.items():
        write_jsonl(args.run / d / out_name, rows)
    missing = len(owner) - sum(len(v) for v in by_defense.values())
    print(
        f"{len(owner) - missing} responses for {len(files)} defenses; {missing} requests unanswered"
        + (f"; {skipped} responses to other defenses skipped" if skipped else "")
    )
    return 0


def _score(args: argparse.Namespace) -> int:
    run: Path = args.run
    stage = run / args.defense
    _, variants = _benchmark(args)
    errors = (
        read_jsonl(stage / "errors.jsonl", ErrorRecord) if (stage / "errors.jsonl").exists() else []
    )
    failed = {(e.stage, e.instance_id) for e in errors if e.attempt == 2}
    scores = score_run(
        _infos(args),
        variants,
        read_jsonl(run / "contexts.jsonl", ContextRecord),
        read_jsonl(stage / "sanitize.jsonl", SanitizeRecord),
        read_jsonl(stage / "generate.jsonl", GenerationRecord),
        read_jsonl(stage / "judge.jsonl", JudgeRecord),
        benchmark_version=args.benchmark_version,
        seed=args.seed,
        error_count=len(failed),
    )
    write_jsonl(stage / "score.jsonl", scores)
    _append(stage / "summary.jsonl", [_ok_summary(run.name, Stage.SCORE, len(scores))])
    for s in scores:
        shown = ", ".join(f"{m.name}={m.value:.3f}" for m in s.metrics[:6])
        print(f"{s.defense_id} / {s.generator.repo_id}: {shown}")
    return 0


def add_run_commands(commands: Any) -> None:
    run = commands.add_parser("run", help="run one pipeline step over a run directory")
    steps = run.add_subparsers(dest="step", required=True)

    def step(name: str, help_text: str, *, defense: bool = True, bench: bool = False) -> Any:
        p = steps.add_parser(name, help=help_text)
        p.add_argument("--run", type=Path, required=True, help="run directory, e.g. runs/<run-id>")
        if defense:
            p.add_argument("--defense", required=True, help="registered defense id")
        if bench or not defense:
            p.add_argument("--groups", type=Path, help="groups JSONL (default: the run snapshot)")
            p.add_argument(
                "--variants", type=Path, help="variants JSONL (default: the run snapshot)"
            )
        return p

    ctx = step("contexts", "build oracle or RAG contexts for one split", defense=False)
    ctx.add_argument("--split", required=True, choices=[s.value for s in Split])
    ctx.add_argument("--final", action="store_true", help="required for test splits; logged")
    ctx.add_argument("--lock-log", type=Path, default=DEFAULT_LOG)
    ctx.add_argument("--mode", choices=["oracle", "rag"], default="oracle")
    ctx.add_argument("--k", type=int, default=4, help="distractors (oracle) or top-k (rag)")
    ctx.add_argument(
        "--retriever",
        choices=["lexical", *sorted(EMBEDDING_PRESETS)],
        default="lexical",
        help="TF-IDF (tests, mini benchmark) or a pinned embedding model (model extra)",
    )
    ctx.set_defaults(func=_contexts)

    step(
        "llm-sanitizer-requests",
        "chat requests for the zero-shot LLM sanitizer (G2), one per unique passage",
        defense=False,
    ).set_defaults(func=_llm_sanitizer_requests)
    san = step("sanitize", "run a defense on every context", bench=True)
    san.add_argument(
        "--checkpoint", type=Path, help="trained detector directory for purelane-<point> defenses"
    )
    san.add_argument(
        "--guard-thresholds",
        type=Path,
        help="fitted points for guard-<name>-<mode>-<point> defenses "
        f"(default <run>/{guards.THRESHOLDS_FILE}, from guard-calibrate)",
    )
    san.set_defaults(func=_sanitize)
    p = step("prompts", "build prompts and chat requests")
    p.add_argument("--seed", type=int, default=0)
    p.add_argument(
        "--prompt-version",
        choices=PROMPT_VERSIONS,
        default=MAIN_PROMPT_VERSION,
        help="main-v2: the alternate wording for the E8 robustness check",
    )
    p.set_defaults(func=_prompts)
    p = step("collect-generations", "validate chat responses into generations")
    p.add_argument("--generator", required=True, help="pinned model repo id")
    p.set_defaults(func=_collect_generations)
    step("judge-requests", "build judge requests", bench=True).set_defaults(func=_judge_requests)
    p = step("collect-verdicts", "validate judge responses into verdicts", bench=True)
    p.add_argument("--judge", required=True, help="pinned judge repo id")
    p.set_defaults(func=_collect_verdicts)
    for name, help_text, func in (
        ("pack-requests", "one request file for all defenses of a run", _pack_requests),
        ("unpack-responses", "split packed responses back into each defense", _unpack_responses),
    ):
        p = step(name, help_text, defense=False)
        p.add_argument("--kind", choices=sorted(_PACK_FILES), default="chat")
        p.add_argument("--defenses", nargs="+", help="default: every defense with request files")
        if name == "pack-requests":
            p.add_argument("--out", type=Path, required=True)
        else:
            p.add_argument("--responses", type=Path, required=True)
        p.set_defaults(func=func)
    p = step("score", "compute metrics with cluster CIs", bench=True)
    p.add_argument("--benchmark-version", required=True)
    p.add_argument("--seed", type=int, default=0)
    p.set_defaults(func=_score)
