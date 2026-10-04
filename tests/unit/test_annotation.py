"""Human annotation tooling (PLAN §4.9): Label Studio tasks, export conversion, agreement."""

from __future__ import annotations

import xml.etree.ElementTree as ET  # parsing our own constant config in a test
from typing import Any

import pytest

from purelane_bench.annotation import (
    LABEL_CONFIG,
    LABEL_CONFIG_VERSION,
    HumanLabel,
    agreement_by_domain,
    labeler_agreement,
    parse_export,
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
    assert (root / "ls" / "label_config.xml").read_text(encoding="utf-8").startswith("<View>")
    export = [
        ls_task(
            "s0", (1, "yes", "none", "directive_reader"), (2, "yes", "none", "directive_reader")
        )
    ]
    (root / "export.json").write_text(json.dumps(export), encoding="utf-8")
    capsys.readouterr()
    assert main(["annotation-agreement", "--export", str(root / "export.json")]) == 0
    assert json.loads(capsys.readouterr().out)["email"]["n"] == 1.0
