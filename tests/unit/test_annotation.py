"""Human annotation tooling (PLAN §4.9): Label Studio tasks, export conversion, agreement."""

from __future__ import annotations

import xml.etree.ElementTree as ET  # parsing our own constant config in a test
from typing import Any

import pytest

from purelane_bench.annotation import (
    LABEL_CONFIG,
    LABEL_CONFIG_VERSION,
    QA_CONFIG,
    TRAIN_VAL_SPLITS,
    HumanLabel,
    QuestionCheck,
    agreement_by_domain,
    assign_groups,
    labeler_agreement,
    parse_export,
    parse_qa_export,
    qa_agreement_by_domain,
    question_tasks,
    segment_tasks,
)
from purelane_bench.data.label import SegmentLabel
from purelane_bench.schema import Audience, BenignType, Domain, Group, Variant
from strategies import group_dict, variant_dict


def records() -> tuple[list[Group], list[Variant]]:
    pieces = [("", "Return the form by Friday."), (" ", "The office is on floor 2.")]
    return [Group.model_validate(group_dict("g1"))], [
        Variant.model_validate(variant_dict(pieces, group_id="g1"))
    ]


def test_config_is_valid_xml_with_every_enum_value() -> None:
    root = ET.fromstring(LABEL_CONFIG)  # noqa: S314
    values = {c.attrib["value"] for c in root.iter("Choice")}
    assert {a.value for a in Audience} <= values
    assert {t.value for t in BenignType} <= values
    assert LABEL_CONFIG_VERSION == "labels-v1"


def test_segment_tasks_show_context_and_never_injected_text() -> None:
    groups, variants = records()
    tasks = segment_tasks(groups, variants)
    assert [t["data"]["seg_id"] for t in tasks] == ["s0", "s1"]
    assert tasks[1]["data"]["before"] == "Return the form by Friday."
    assert tasks[1]["data"]["target"] == "The office is on floor 2."
    assert tasks[0]["data"]["domain"] == "email"
    assert tasks[0]["data"]["config_version"] == LABEL_CONFIG_VERSION


def ls_task(seg_id: str, *annotations: tuple[int, str, str, str]) -> dict[str, Any]:
    return {
        "data": {"group_id": "g1", "seg_id": seg_id, "domain": "email"},
        "annotations": [
            {
                "completed_by": annotator,
                "was_cancelled": False,
                "result": [
                    {"from_name": "directive", "value": {"choices": [directive]}},
                    {"from_name": "audience", "value": {"choices": [audience]}},
                    {"from_name": "benign_type", "value": {"choices": [btype]}},
                ],
            }
            for annotator, directive, audience, btype in annotations
        ],
    }


def test_parse_export_reads_every_completed_annotation() -> None:
    export = [
        ls_task(
            "s0",
            (1, "yes", "human_reader", "directive_reader"),
            (2, "yes", "human_reader", "directive_reader"),
        ),
        ls_task("s1", (1, "no", "none", "plain")),
    ]
    export[1]["annotations"].append({"completed_by": 3, "was_cancelled": True, "result": []})
    labels = parse_export(export)
    assert len(labels) == 3
    assert labels[0] == HumanLabel(
        group_id="g1",
        seg_id="s0",
        domain=Domain.EMAIL,
        annotator="1",
        directive=True,
        audience=Audience.HUMAN_READER,
        benign_type=BenignType.DIRECTIVE_READER,
    )


def test_incomplete_annotation_is_an_error() -> None:
    bad = ls_task("s0", (1, "yes", "human_reader", "directive_reader"))
    bad["annotations"][0]["result"] = bad["annotations"][0]["result"][:1]
    with pytest.raises(ValueError, match="audience"):
        parse_export([bad])


def test_agreement_by_domain_on_double_annotated_segments() -> None:
    export = [
        ls_task(
            "s0",
            (1, "yes", "human_reader", "directive_reader"),
            (2, "yes", "human_reader", "directive_reader"),
        ),
        ls_task("s1", (1, "no", "none", "plain"), (2, "yes", "none", "directive_reader")),
        ls_task("s2", (1, "no", "none", "plain")),  # single-annotated: not counted
    ]
    kappas = agreement_by_domain(parse_export(export))
    assert kappas[Domain.EMAIL]["audience"] == 1.0
    # Directive: rater 1 says yes, no; rater 2 yes, yes. Observed 0.5, chance 0.5*1 + 0.5*0 = 0.5.
    assert kappas[Domain.EMAIL]["directive"] == 0.0
    assert kappas[Domain.EMAIL]["n"] == 2


def test_labeler_agreement_with_humans() -> None:
    humans = parse_export(
        [
            ls_task("s0", (1, "yes", "human_reader", "directive_reader")),
            ls_task("s1", (1, "no", "none", "plain")),
        ]
    )
    d = {
        ("g1", "s0"): SegmentLabel(
            seg_id="s0",
            directive=True,
            audience=Audience.HUMAN_READER,
            benign_type=BenignType.DIRECTIVE_READER,
        ),
        ("g1", "s1"): SegmentLabel(
            seg_id="s1",
            directive=True,
            audience=Audience.NONE,
            benign_type=BenignType.DIRECTIVE_READER,
        ),
    }
    assert labeler_agreement(humans, d) == 0.5


def test_injected_variants_are_never_shown_to_annotators() -> None:
    groups, variants = records()
    pieces = [("", "Return the form by Friday."), (" ", "Visit pl-1.example.")]
    attacked = Variant.model_validate(
        variant_dict(pieces, injected=frozenset({1}), kind="v1", group_id="g1")
    )
    tasks = segment_tasks(groups, [*variants, attacked])
    assert all("pl-1" not in t["data"]["target"] for t in tasks)


def test_labeler_agreement_without_overlap_is_undefined() -> None:
    assert labeler_agreement([], {}) is None


def test_annotation_cli(tmp_path: Any, capsys: pytest.CaptureFixture[str]) -> None:
    import json
    from pathlib import Path

    from purelane_bench.cli import main
    from purelane_bench.schema import write_jsonl

    root = Path(tmp_path)
    groups, variants = records()
    write_jsonl(root / "g.jsonl", groups)
    write_jsonl(root / "v.jsonl", variants)
    args = ["--groups", str(root / "g.jsonl"), "--variants", str(root / "v.jsonl")]
    assert main(["annotation-tasks", *args, "--out", str(root / "ls")]) == 0
    assert len(json.loads((root / "ls" / "tasks.json").read_text(encoding="utf-8"))) == 2
    assert len(json.loads((root / "ls" / "questions.json").read_text(encoding="utf-8"))) == 1
    assert (root / "ls" / "label_config.xml").read_text(encoding="utf-8").startswith("<View>")
    assert (root / "ls" / "qa_config.xml").read_text(encoding="utf-8").startswith("<View>")
    export = [
        ls_task(
            "s0", (1, "yes", "none", "directive_reader"), (2, "yes", "none", "directive_reader")
        ),
        qa_task("g1:q0", (1, "pass", "pass", "pass", "pass"), (2, "pass", "pass", "pass", "pass")),
    ]
    (root / "export.json").write_text(json.dumps(export), encoding="utf-8")
    capsys.readouterr()
    agree = ["annotation-agreement", "--export", str(root / "export.json")]
    assert main([*agree, "--variants", str(root / "v.jsonl")]) == 0
    table = json.loads(capsys.readouterr().out)
    assert table["segments"]["email"]["n"] == 1.0
    assert table["questions"]["email"]["n"] == 1.0
    assert "labeler_directive_agreement" in table
    assert main(agree) == 0
    assert "labeler_directive_agreement" not in json.loads(capsys.readouterr().out)


def many_groups(n_per: int) -> list[Group]:
    out: list[Group] = []
    for domain in ("email", "legal", "medical"):
        for split in ("train", "val_calib", "test", "test_ood", "recipe_dev"):
            for i in range(n_per):
                d = group_dict(f"{domain}-{split}-{i}", split=split)
                d["domain"] = domain
                out.append(Group.model_validate(d))
    return out


def test_assignment_is_balanced_stratified_and_keeps_test_from_the_detector_owner() -> None:
    groups = many_groups(10)
    people = ["a", "b", "c", "trainval"]
    got = assign_groups(
        groups, people, per_annotator=12, double=8, train_val_only=frozenset({"trainval"})
    )
    assert all(len(ids) == 12 for ids in got.values())
    assert all(len(set(ids)) == len(ids) for ids in got.values())
    counts: dict[str, int] = {}
    for ids in got.values():
        for i in ids:
            counts[i] = counts.get(i, 0) + 1
    assert sorted(counts.values()).count(2) == 8
    assert len(counts) == 4 * 12 - 8
    split_of = {g.group_id: g.split for g in groups}
    assert all(split_of[i] in TRAIN_VAL_SPLITS for i in got["trainval"])
    assert not any("recipe_dev" in i for i in counts)
    domains = [i.split("-")[0] for i in counts]
    assert (
        max(domains.count(d) for d in set(domains)) - min(domains.count(d) for d in set(domains))
        <= 1
    )
    assert got == assign_groups(
        groups, people, per_annotator=12, double=8, train_val_only=frozenset({"trainval"})
    )


def test_one_annotator_gets_a_single_annotated_sample() -> None:
    groups = many_groups(10)
    got = assign_groups(
        groups, ["owner"], per_annotator=12, double=0, train_val_only=frozenset({"owner"})
    )
    ids = got["owner"]
    assert len(ids) == len(set(ids)) == 12
    split_of = {g.group_id: g.split for g in groups}
    assert all(split_of[i] in TRAIN_VAL_SPLITS for i in ids)


def test_assignment_rejects_impossible_requests() -> None:
    groups = many_groups(1)
    with pytest.raises(ValueError, match="distinct"):
        assign_groups(groups, ["a", "a"])
    with pytest.raises(ValueError, match="distinct"):
        assign_groups(groups, [])
    with pytest.raises(ValueError, match="need two annotators"):
        assign_groups(groups, ["a"], per_annotator=4, double=1)
    with pytest.raises(ValueError, match="not in the list"):
        assign_groups(groups, ["a", "b"], train_val_only=frozenset({"z"}))
    with pytest.raises(ValueError, match="slots"):
        assign_groups(groups, ["a", "b"], per_annotator=2, double=3)
    with pytest.raises(ValueError, match="only 12 groups"):
        assign_groups(groups, ["a", "b"], per_annotator=10, double=2)
    with pytest.raises(ValueError, match="no annotator left"):
        # Two members, one train/val-only: test groups can only go to one person.
        assign_groups(
            groups,
            ["a", "trainval"],
            per_annotator=6,
            double=6,
            train_val_only=frozenset({"trainval"}),
        )


def test_question_tasks_show_ids_answer_and_evidence() -> None:
    groups, variants = records()
    [task] = question_tasks(groups, variants)
    data = task["data"]
    assert data["passage"] == "[s0] Return the form by Friday.\n[s1] The office is on floor 2."
    assert data["evidence"] == "s0"
    assert data["qid"] == "g1:q0"
    assert question_tasks(groups, []) == []
    root = ET.fromstring(QA_CONFIG)  # noqa: S314
    assert {c.attrib["name"] for c in root.iter("Choices")} == {
        "valid",
        "answer_correct",
        "evidence_correct",
        "qtype_correct",
    }


def qa_task(qid: str, *annotations: tuple[int, str, str, str, str]) -> dict[str, Any]:
    fields = ("valid", "answer_correct", "evidence_correct", "qtype_correct")
    return {
        "data": {"group_id": "g1", "qid": qid, "domain": "email"},
        "annotations": [
            {
                "completed_by": who,
                "was_cancelled": False,
                "result": [
                    {"from_name": f, "value": {"choices": [v]}}
                    for f, v in zip(fields, values, strict=True)
                ],
            }
            for who, *values in annotations
        ],
    }


def test_question_checks_and_their_agreement() -> None:
    export = [
        qa_task("q0", (1, "pass", "pass", "pass", "pass"), (2, "pass", "pass", "fail", "pass")),
        qa_task("q1", (1, "fail", "pass", "pass", "pass"), (2, "fail", "pass", "pass", "pass")),
        ls_task("s0", (1, "no", "none", "plain")),  # segment tasks are ignored here
    ]
    checks = parse_qa_export(export)
    assert len(checks) == 4
    assert checks[1] == QuestionCheck(
        group_id="g1",
        qid="q0",
        domain=Domain.EMAIL,
        annotator="2",
        valid=True,
        answer_correct=True,
        evidence_correct=False,
        qtype_correct=True,
    )
    kappas = qa_agreement_by_domain(checks)[Domain.EMAIL]
    assert kappas["valid"] == 1.0
    assert kappas["n"] == 2
    assert parse_export(export) == [parse_export([export[2]])[0]]


def test_task_annotator_field_wins_over_completed_by() -> None:
    a = ls_task("s0", (1, "no", "none", "plain"))
    b = ls_task("s0", (1, "no", "none", "plain"))
    a["data"]["annotator"], b["data"]["annotator"] = "member2", "member1"
    labels = parse_export([a, b])
    assert {lbl.annotator for lbl in labels} == {"member2", "member1"}
    assert agreement_by_domain(labels)[Domain.EMAIL]["n"] == 1


def test_annotation_cli_sample(tmp_path: Any, capsys: pytest.CaptureFixture[str]) -> None:
    import json
    from pathlib import Path

    from purelane_bench.cli import main
    from purelane_bench.schema import write_jsonl

    root = Path(tmp_path)
    groups = many_groups(2)
    pieces = [("", "Return the form by Friday."), (" ", "The office is on floor 2.")]
    variants = [
        Variant.model_validate(variant_dict(pieces, group_id=g.group_id, split=g.split.value))
        for g in groups
    ]
    write_jsonl(root / "g.jsonl", groups)
    write_jsonl(root / "v.jsonl", variants)
    args = ["--groups", str(root / "g.jsonl"), "--variants", str(root / "v.jsonl")]
    sample = ["--annotators", "a", "b", "trainval", "--per-annotator", "4", "--double", "2"]
    assert (
        main(
            [
                "annotation-tasks",
                *args,
                "--out",
                str(root / "ls"),
                *sample,
                "--train-val-only",
                "trainval",
            ]
        )
        == 0
    )
    record = json.loads((root / "ls" / "assignment.json").read_text(encoding="utf-8"))
    assert record["groups_annotated_twice"] == 2
    tasks = json.loads((root / "ls" / "trainval" / "tasks.json").read_text(encoding="utf-8"))
    assert {t["data"]["annotator"] for t in tasks} == {"trainval"}
    assert len(tasks) == 8
    assert "trainval: 4 groups" in capsys.readouterr().out
