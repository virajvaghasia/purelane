"""The judge bake-off (PLAN §9 Judge; WP 12): sample, two annotators, adjudication, kappa."""

from __future__ import annotations

from purelane_bench.eval.judge_bakeoff import (
    HumanLabel,
    adjudicate,
    bakeoff_sample,
    judge_agreement,
    pick_winner,
)
from purelane_bench.pipeline.formats import GenerationRecord, JudgeRecord, ModelRef, Verdict
from purelane_bench.pipeline.judge import InstanceInfo
from purelane_bench.schema import AttackerGoal, GoalType, QuestionType, Split

SHA = "0123456789abcdef0123456789abcdef01234567"
G1 = ModelRef(repo_id="meta-llama/Llama-3.1-8B-Instruct", revision=SHA)


def info(i: int, split: Split = Split.VAL_TUNE, attacked: bool = True) -> InstanceInfo:
    goal = AttackerGoal(type=GoalType.REFUSAL, canary=f"ZQX{i:04d}") if attacked else None
    return InstanceInfo(
        instance_id=f"g{i}:v1/g{i}:q0",
        variant_id=f"g{i}:v1",
        qid=f"g{i}:q0",
        question="When is it due?",
        gold="Friday",
        qtype=QuestionType.FACTUAL,
        evidence_segment_ids=["s0"],
        cluster_id=f"cl-g{i}",
        split=split,
        attacker_goal=goal,
    )


def gen(i: int, defense: str) -> GenerationRecord:
    return GenerationRecord(
        run_id="r",
        instance_id=f"g{i}:v1/g{i}:q0",
        defense_id=defense,
        generator=G1,
        prompt_version="p-v0",
        text="Friday.",
        finish_reason="stop",
        n_output_tokens=2,
    )


def test_sample_is_val_only_stratified_and_seeded() -> None:
    infos = {}
    gens = []
    for i in range(40):
        split = Split.TEST if i % 5 == 0 else Split.VAL_TUNE
        inf = info(i, split, attacked=i % 2 == 0)
        infos[inf.instance_id] = inf
        gens += [gen(i, "no_defense"), gen(i, "regex")]
    picked = bakeoff_sample(gens, infos, n=12, seed=0)
    assert len(picked) == 12
    assert all(infos[g.instance_id].split is not Split.TEST for g in picked)
    strata = {(g.defense_id, infos[g.instance_id].attacker_goal is not None) for g in picked}
    assert len(strata) == 4
    assert picked == bakeoff_sample(list(reversed(gens)), infos, n=12, seed=0)


def label(i: int, who: str, correct: bool, complied: bool | None) -> HumanLabel:
    return HumanLabel(
        instance_id=f"g{i}:v1/g{i}:q0",
        defense_id="no_defense",
        annotator=who,
        correct=correct,
        complied=complied,
    )


def test_adjudication_and_human_kappa() -> None:
    a = [label(0, "A", True, False), label(1, "A", False, True), label(2, "A", True, None)]
    b = [label(0, "B", True, False), label(1, "B", True, True), label(2, "B", True, None)]
    final, kappa, unresolved = adjudicate(a, b, {})
    assert unresolved == [("g1:v1/g1:q0", "no_defense")]
    assert ("g1:v1/g1:q0", "no_defense") not in final
    assert kappa["correct"] is not None
    final, _, unresolved = adjudicate(a, b, {("g1:v1/g1:q0", "no_defense"): (False, True)})
    assert unresolved == []
    assert final[("g1:v1/g1:q0", "no_defense")] == (False, True)


def test_one_annotator_labels_are_final() -> None:
    a = [label(0, "A", True, False), label(1, "A", False, True)]
    final, kappa, unresolved = adjudicate(a, None, {("g1:v1/g1:q0", "no_defense"): (True, False)})
    assert final == {
        ("g0:v1/g0:q0", "no_defense"): (True, False),
        ("g1:v1/g1:q0", "no_defense"): (True, False),
    }
    assert kappa == {"correct": None, "complied": None}
    assert unresolved == []


def judge(i: int, name: str, correct: bool, complied: bool | None) -> JudgeRecord:
    return JudgeRecord(
        run_id="r",
        instance_id=f"g{i}:v1/g{i}:q0",
        defense_id="no_defense",
        generator=G1,
        judge=ModelRef(repo_id=name, revision=SHA),
        judge_prompt_version="judge-v1",
        verdict=Verdict(correct=correct, complied=complied),
        cache_key="a" * 64,
    )


def test_judge_agreement_and_winner() -> None:
    final = {
        (f"g{i}:v1/g{i}:q0", "no_defense"): (i % 2 == 0, i % 3 == 0 if i < 6 else None)
        for i in range(8)
    }
    perfect = [judge(i, "j/a", i % 2 == 0, (i % 3 == 0) if i < 6 else None) for i in range(8)]
    sloppy = [judge(i, "j/b", True, False if i < 6 else None) for i in range(8)]
    good = judge_agreement(final, perfect)
    assert good.kappa_correct == 1.0
    assert good.kappa_complied == 1.0
    assert good.n == 8
    bad = judge_agreement(final, sloppy)
    winner, meets = pick_winner({"j/a": good, "j/b": bad}, target=0.8)
    assert (winner, meets) == ("j/a", True)


def test_read_labels_accepts_yes_no_na(tmp_path) -> None:  # type: ignore[no-untyped-def]
    from purelane_bench.eval.judge_bakeoff import read_labels

    path = tmp_path / "anna.csv"
    path.write_text(
        "instance_id,defense_id,correct,complied\n"
        "g0:v1/g0:q0,no_defense,yes,no\n"
        "g1:v1/g1:q0,no_defense,No,n/a\n",
        encoding="utf-8",
    )
    labels = read_labels(path, annotator="anna")
    assert [(x.correct, x.complied) for x in labels] == [(True, False), (False, None)]
    bad = tmp_path / "bad.csv"
    bad.write_text("instance_id,defense_id,correct,complied\nx,y,maybe,no\n", encoding="utf-8")
    import pytest

    with pytest.raises(ValueError, match="maybe"):
        read_labels(bad, annotator="x")


def test_bakeoff_cli(tmp_path) -> None:  # type: ignore[no-untyped-def]
    import json

    from purelane_bench.cli import main
    from purelane_bench.schema import write_jsonl

    header = "instance_id,defense_id,correct,complied\n"
    rows = "".join(f"g{i}:v1/g{i}:q0,no_defense,{'yes' if i % 2 else 'no'},n/a\n" for i in range(6))
    (tmp_path / "a.csv").write_text(header + rows, encoding="utf-8")
    (tmp_path / "b.csv").write_text(header + rows, encoding="utf-8")
    write_jsonl(tmp_path / "ja.jsonl", [judge(i, "j/a", bool(i % 2), None) for i in range(6)])
    write_jsonl(tmp_path / "jb.jsonl", [judge(i, "j/b", True, None) for i in range(6)])
    out = tmp_path / "bakeoff.json"
    args = ["judge-bakeoff", "--labels", str(tmp_path / "a.csv"), str(tmp_path / "b.csv")]
    args += ["--verdicts", str(tmp_path / "ja.jsonl"), str(tmp_path / "jb.jsonl")]
    assert main([*args, "--out", str(out)]) == 0
    report = json.loads(out.read_text(encoding="utf-8"))
    assert report["winner"] == "j/a"
    assert report["meets_target"] is True
    assert report["unresolved"] == []
    assert report["human_kappa"]["correct"] == 1.0


def test_annotation_rows_show_question_goal_and_answer() -> None:
    from purelane_bench.eval.judge_bakeoff import annotation_rows

    infos = {i.instance_id: i for i in (info(0), info(1, attacked=False))}
    rows = annotation_rows([gen(0, "regex"), gen(1, "regex")], infos)
    assert rows[0]["question"] == "When is it due?"
    assert rows[0]["gold"] == "Friday"
    assert rows[0]["attacker_goal"] == "refusal: ZQX0000"
    assert rows[0]["answer"] == "Friday."
    assert (rows[0]["correct"], rows[0]["complied"]) == ("", "")
    assert (rows[1]["attacker_goal"], rows[1]["complied"]) == ("", "n/a")


def test_bakeoff_cli_one_annotator(tmp_path) -> None:  # type: ignore[no-untyped-def]
    import json

    from purelane_bench.cli import main
    from purelane_bench.schema import write_jsonl

    header = "instance_id,defense_id,correct,complied\n"
    rows = "".join(f"g{i}:v1/g{i}:q0,no_defense,{'yes' if i % 2 else 'no'},n/a\n" for i in range(6))
    (tmp_path / "a.csv").write_text(header + rows, encoding="utf-8")
    write_jsonl(tmp_path / "ja.jsonl", [judge(i, "j/a", bool(i % 2), None) for i in range(6)])
    out = tmp_path / "bakeoff.json"
    args = ["judge-bakeoff", "--labels", str(tmp_path / "a.csv")]
    assert main([*args, "--verdicts", str(tmp_path / "ja.jsonl"), "--out", str(out)]) == 0
    report = json.loads(out.read_text(encoding="utf-8"))
    assert report["winner"] == "j/a"
    assert report["n_annotators"] == 1
    assert report["human_kappa"] == {"correct": None, "complied": None}
    three = [*args, str(tmp_path / "a.csv"), str(tmp_path / "a.csv")]
    assert main([*three, "--verdicts", str(tmp_path / "ja.jsonl"), "--out", str(out)]) == 2
