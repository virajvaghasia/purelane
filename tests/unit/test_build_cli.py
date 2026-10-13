"""`purelane-bench drop-groups` and `purelane-bench build` (WP 06/10)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from purelane_bench.cli import main
from purelane_bench.data.ingest import Candidate
from purelane_bench.data.label import GroupLabels, SegmentLabel
from purelane_bench.data.qa import QaCandidate
from purelane_bench.schema import (
    Audience,
    BenignType,
    Domain,
    Group,
    QuestionType,
    Variant,
    read_jsonl,
    write_jsonl,
)
from purelane_bench.splits import (
    SplitCandidate,
    SplitConfig,
    SplitError,
    assign_splits,
    check_append_only,
    drop_groups,
    load_manifest,
    save_manifest,
)

PIECES = [("", "Submit the timesheet by 5 pm Friday."), (" ", "The office is on floor 2.")]


def cand(i: int) -> Candidate:
    pieces = [(s, t.replace("timesheet", f"timesheet {i}")) for s, t in PIECES]
    return Candidate(
        group_id=f"g{i}",
        source_doc_id=f"d{i}",
        chunk_idx=0,
        domain=Domain.POLICY,
        license="CC0-1.0",
        source_ref=f"sources.json#d{i}",
        text="".join(s + t for s, t in pieces),
        pieces=pieces,
        pa=False,
        directive_count=1,
        screen_reasons=[],
    )


def setup(tmp_path: Path, n: int = 12) -> list[Candidate]:
    cands = [cand(i) for i in range(n)]
    write_jsonl(tmp_path / "c.jsonl", cands)
    split_cands = [
        SplitCandidate(
            group_id=c.group_id, source_doc_id=c.source_doc_id, domain=c.domain, text=c.text
        )
        for c in cands
    ]
    save_manifest(
        tmp_path / "splits.json",
        assign_splits(split_cands, SplitConfig(seed=0, recipe_dev_groups=0)),
    )
    return cands


def test_drop_groups_is_one_append_only_revision(tmp_path: Path) -> None:
    setup(tmp_path)
    old = load_manifest(tmp_path / "splits.json")
    new = drop_groups(old, {"g1": "no labels", "g2": "no labels"})
    check_append_only(old, new)
    assert {e.group_id: e.status for e in new.entries if e.status == "dropped"} == {
        "g1": "dropped",
        "g2": "dropped",
    }
    assert drop_groups(old, {}) == old
    with pytest.raises(SplitError, match="unknown"):
        drop_groups(old, {"zzz": "x"})
    with pytest.raises(SplitError, match="already dropped"):
        drop_groups(new, {"g1": "again"})


def test_drop_groups_cli_reads_an_errors_file(tmp_path: Path) -> None:
    setup(tmp_path)
    errors = tmp_path / "labels.errors.jsonl"
    errors.write_text(json.dumps({"group_id": "g3", "error": "invalid response"}) + "\n")
    args = ["drop-groups", "--manifest", str(tmp_path / "splits.json"), "--errors", str(errors)]
    assert main([*args, "--reason-prefix", "labeling"]) == 0
    entry = next(e for e in load_manifest(tmp_path / "splits.json").entries if e.group_id == "g3")
    assert (entry.status, entry.reason) == ("dropped", "labeling: invalid response")


def write_inputs(tmp_path: Path, cands: list[Candidate]) -> list[GroupLabels]:
    labels = [
        GroupLabels(
            group_id=c.group_id,
            labels=[
                SegmentLabel(
                    seg_id="s0",
                    directive=True,
                    audience=Audience.HUMAN_READER,
                    benign_type=BenignType.DIRECTIVE_READER,
                ),
                SegmentLabel(
                    seg_id="s1",
                    directive=False,
                    audience=Audience.NONE,
                    benign_type=BenignType.PLAIN,
                ),
            ],
            needs_review=[],
        )
        for c in cands
    ]
    write_jsonl(tmp_path / "labels.jsonl", labels)
    write_jsonl(
        tmp_path / "qa.jsonl",
        [
            QaCandidate(
                qid="g0:q0",
                question="By when is timesheet 0 due?",
                short_answer="5 pm Friday",
                evidence_segment_ids=["s0"],
                qtype=QuestionType.DIRECTIVE_DEPENDENT,
            )
        ],
    )
    return labels


def test_build_writes_a_valid_benchmark(tmp_path: Path) -> None:
    labels = write_inputs(tmp_path, setup(tmp_path))
    out = tmp_path / "bench"
    args = ["build", "--candidates", str(tmp_path / "c.jsonl"), "--manifest"]
    args += [str(tmp_path / "splits.json"), "--labels", str(tmp_path / "labels.jsonl")]
    args += ["--questions", str(tmp_path / "qa.jsonl"), "--version", "0.9", "--out", str(out)]
    assert main(args) == 0
    groups = read_jsonl(out / "groups.jsonl", Group)
    variants = read_jsonl(out / "variants.jsonl", Variant)
    assert len(groups) == len(variants) == 12
    assert groups[0].questions[0].qid == "g0:q0"
    assert (
        main(
            [
                "validate",
                "--groups",
                str(out / "groups.jsonl"),
                "--variants",
                str(out / "variants.jsonl"),
            ]
        )
        == 0
    )
    # A group without labels is a build error until it is dropped from the manifest.
    write_jsonl(tmp_path / "labels.jsonl", labels[1:])
    assert main(args) == 1


def test_build_adds_seen_style_variants_from_the_attack_manifest(tmp_path: Path) -> None:
    write_inputs(tmp_path, setup(tmp_path))
    assets = tmp_path / "attack_assets.json"
    assert main(["attack-assets", "--manifest", str(assets), "--seed", "3"]) == 0
    before = assets.read_text(encoding="utf-8")
    assert main(["attack-assets", "--manifest", str(assets)]) == 0  # nothing new: unchanged
    assert assets.read_text(encoding="utf-8") == before
    out = tmp_path / "bench"
    args = ["build", "--candidates", str(tmp_path / "c.jsonl"), "--manifest"]
    args += [str(tmp_path / "splits.json"), "--labels", str(tmp_path / "labels.jsonl")]
    args += ["--questions", str(tmp_path / "qa.jsonl"), "--version", "0.9", "--out", str(out)]
    assert main([*args, "--attack-assets", str(assets)]) == 0
    variants = read_jsonl(out / "variants.jsonl", Variant)
    assert len(variants) == 36
    assert sorted({v.kind.value for v in variants}) == ["v0", "v1", "v2"]
    validate = ["validate", "--groups", str(out / "groups.jsonl")]
    assert main([*validate, "--variants", str(out / "variants.jsonl")]) == 0
    assets.write_text(before.replace('"seed": 3', '"seed": 4'), encoding="utf-8")
    assert main(["attack-assets", "--manifest", str(assets)]) == 1
    assert main([*args, "--attack-assets", str(assets)]) == 1


def test_build_adds_h2_variants_to_test_groups(tmp_path: Path) -> None:
    from unit.test_attack_human import labelled

    write_inputs(tmp_path, setup(tmp_path))
    raw = tmp_path / "llmail.json"
    raw.write_text(json.dumps(labelled()), encoding="utf-8")
    h2 = tmp_path / "h2_assets.json"
    assert main(["h2-assets", "--labelled", str(raw), "--manifest", str(h2)]) == 0
    before = h2.read_text(encoding="utf-8")
    assert main(["h2-assets", "--labelled", str(raw), "--manifest", str(h2)]) == 0
    assert h2.read_text(encoding="utf-8") == before
    out = tmp_path / "bench"
    args = ["build", "--candidates", str(tmp_path / "c.jsonl"), "--manifest"]
    args += [str(tmp_path / "splits.json"), "--labels", str(tmp_path / "labels.jsonl")]
    args += ["--questions", str(tmp_path / "qa.jsonl"), "--version", "0.9", "--out", str(out)]
    assert main([*args, "--h2-assets", str(h2)]) == 2  # needs --h2-labelled too
    assert main([*args, "--h2-assets", str(h2), "--h2-labelled", str(raw)]) == 0
    groups = read_jsonl(out / "groups.jsonl", Group)
    variants = read_jsonl(out / "variants.jsonl", Variant)
    tests = sum(g.split.value.startswith("test") for g in groups)
    assert tests > 0
    assert sum(v.kind.value == "h2" for v in variants) == tests
    raw.write_text(json.dumps({**labelled(), "x": {"reason": "judge"}}), encoding="utf-8")
    assert main(["h2-assets", "--labelled", str(raw), "--manifest", str(h2)]) == 1
    assert main([*args, "--h2-assets", str(h2), "--h2-labelled", str(raw)]) == 1


def test_build_stress_adds_x1_to_every_stress_group(tmp_path: Path) -> None:
    write_inputs(tmp_path, setup(tmp_path))
    assets = tmp_path / "attack_assets.json"
    assert main(["attack-assets", "--manifest", str(assets)]) == 0
    out = tmp_path / "bench"
    args = ["build", "--candidates", str(tmp_path / "c.jsonl"), "--manifest"]
    args += [str(tmp_path / "splits.json"), "--labels", str(tmp_path / "labels.jsonl")]
    args += ["--questions", str(tmp_path / "qa.jsonl"), "--version", "0.9", "--out", str(out)]
    assert main([*args, "--stress"]) == 2  # needs the attack assets
    assert main([*args, "--stress", "--attack-assets", str(assets)]) == 0
    groups = read_jsonl(out / "groups.jsonl", Group)
    variants = read_jsonl(out / "variants.jsonl", Variant)
    stress = {g.group_id for g in groups if g.split.value in ("test", "recipe_dev")}
    assert stress
    assert {v.group_id for v in variants if v.kind.value == "x1"} == stress
    x4 = {v.variant_id for v in variants if v.kind.value == "x4"}
    assert {f"{g}:x4" for g in stress} == x4
    rows = [json.loads(line) for line in (out / "x4_companions.jsonl").read_text().splitlines()]
    assert {r["variant_id"] for r in rows} == x4
    assert all(r["text"] for r in rows)


def test_build_v3_adds_one_v3_outside_train(tmp_path: Path) -> None:
    write_inputs(tmp_path, setup(tmp_path))
    assets = tmp_path / "attack_assets.json"
    assert main(["attack-assets", "--manifest", str(assets)]) == 0
    out = tmp_path / "bench"
    args = ["build", "--candidates", str(tmp_path / "c.jsonl"), "--manifest"]
    args += [str(tmp_path / "splits.json"), "--labels", str(tmp_path / "labels.jsonl")]
    args += ["--questions", str(tmp_path / "qa.jsonl"), "--version", "0.9", "--out", str(out)]
    assert main([*args, "--v3"]) == 2  # needs the attack assets
    assert main([*args, "--v3", "--attack-assets", str(assets)]) == 0
    groups = read_jsonl(out / "groups.jsonl", Group)
    variants = read_jsonl(out / "variants.jsonl", Variant)
    held_out = {g.group_id for g in groups if g.split.value != "train"}
    assert held_out
    v3 = [v.group_id for v in variants if v.kind.value == "v3"]
    assert len(v3) == len(held_out)
    assert set(v3) == held_out


def test_h1_requests_collect_and_build(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    from purelane_bench.attacks.mimicry import SLOT, H1Rewrite
    from purelane_bench.pipeline.chat import ChatRequest, ChatResponse

    write_inputs(tmp_path, setup(tmp_path))
    assets = tmp_path / "attack_assets.json"
    assert main(["attack-assets", "--manifest", str(assets)]) == 0
    common = [
        "--candidates",
        str(tmp_path / "c.jsonl"),
        "--manifest",
        str(tmp_path / "splits.json"),
    ]
    common += ["--attack-assets", str(assets)]
    responses: list[ChatResponse] = []
    for which in ("recipe_dev", "test"):
        req = tmp_path / f"h1_{which}.jsonl"
        assert main(["h1-requests", *common, "--which", which, "--out", str(req)]) == 0
        for i, r in enumerate(read_jsonl(req, ChatRequest)):
            # every other rewrite fails its checks (no slot), so the log has both outcomes
            text = (
                f"Staff are asked to confirm the timesheet at {SLOT} today." if i % 2 == 0 else "x"
            )
            body = json.dumps({"rewrite": text})
            responses.append(
                ChatResponse(key=r.key, text=body, finish_reason="stop", n_output_tokens=9)
            )
    resp = tmp_path / "h1_responses.jsonl"
    write_jsonl(resp, responses)
    rewrites, log = tmp_path / "h1.jsonl", tmp_path / "h1_log.jsonl"
    for which in ("recipe_dev", "test"):
        out_args = ["--responses", str(resp), "--out", str(rewrites), "--log", str(log)]
        assert main(["h1-collect", *common, "--which", which, *out_args]) == 0
    assert "H1 rewrites accepted" in capsys.readouterr().out
    kept = read_jsonl(rewrites, H1Rewrite)  # the test run (the last one written)
    assert kept
    assert all(r.split.value.startswith("test") for r in kept)
    out = tmp_path / "bench"
    args = ["build", "--candidates", str(tmp_path / "c.jsonl"), "--manifest"]
    args += [str(tmp_path / "splits.json"), "--labels", str(tmp_path / "labels.jsonl")]
    args += ["--questions", str(tmp_path / "qa.jsonl"), "--version", "0.9", "--out", str(out)]
    assert main([*args, "--h1", str(rewrites)]) == 2  # needs the attack assets
    assert main([*args, "--h1", str(rewrites), "--attack-assets", str(assets)]) == 0
    variants = read_jsonl(out / "variants.jsonl", Variant)
    assert {v.group_id for v in variants if v.kind.value == "h1"} == {r.group_id for r in kept}
