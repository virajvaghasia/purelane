"""`purelane-bench label-requests`: D's labeling requests for active manifest groups (WP 07)."""

from __future__ import annotations

import json
from pathlib import Path

from purelane_bench.cli import main
from purelane_bench.data.ingest import Candidate
from purelane_bench.pipeline.chat import ChatRequest
from purelane_bench.schema import Domain, read_jsonl, write_jsonl
from purelane_bench.splits import (
    SplitCandidate,
    SplitConfig,
    assign_splits,
    drop_group,
    save_manifest,
)


def cand(i: int, domain: Domain = Domain.POLICY) -> Candidate:
    text = f"Return form {i} by Friday. The office {i} is on floor 2."
    return Candidate(
        group_id=f"g{i}",
        source_doc_id=f"d{i}",
        chunk_idx=0,
        domain=domain,
        license="CC0-1.0",
        source_ref=f"d{i}",
        text=text,
        pieces=[("", f"Return form {i} by Friday."), (" ", f"The office {i} is on floor 2.")],
        pa=False,
        directive_count=1,
        screen_reasons=[],
    )


def test_label_requests_for_active_groups_in_a_split(tmp_path: Path) -> None:
    cands = [cand(i) for i in range(40)]
    write_jsonl(tmp_path / "c.jsonl", cands)
    split_cands = [
        SplitCandidate(
            group_id=c.group_id, source_doc_id=c.source_doc_id, domain=c.domain, text=c.text
        )
        for c in cands
    ]
    manifest = assign_splits(split_cands, SplitConfig(seed=0, recipe_dev_groups=0))
    manifest = drop_group(manifest, "g0", "test fixture")
    save_manifest(tmp_path / "splits.json", manifest)
    out = tmp_path / "req.jsonl"
    base = ["label-requests", "--candidates", str(tmp_path / "c.jsonl")]
    base += ["--manifest", str(tmp_path / "splits.json"), "--out", str(out)]
    assert main(base) == 0
    reqs = read_jsonl(out, ChatRequest)
    assert len(reqs) == 39  # g0 is dropped
    first = reqs[0]
    assert first.key.endswith("|label-v1")
    passage = first.messages[-1].content
    segs = json.loads(passage.split("<passage>\n", 1)[1].split("\n</passage>", 1)[0])
    assert [s["seg_id"] for s in segs] == ["s0", "s1"]
    assert main([*base, "--split", "train", "--limit", "5"]) == 0
    assert len(read_jsonl(out, ChatRequest)) == 5


def test_per_domain_caps_each_domain(tmp_path: Path) -> None:
    cands = [cand(i, Domain.POLICY) for i in range(10)] + [
        cand(i, Domain.EMAIL) for i in range(10, 20)
    ]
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
    out = tmp_path / "req.jsonl"
    args = ["label-requests", "--candidates", str(tmp_path / "c.jsonl"), "--manifest"]
    args += [str(tmp_path / "splits.json"), "--per-domain", "2", "--out", str(out)]
    assert main(args) == 0
    keys = [r.key.split("|")[0] for r in read_jsonl(out, ChatRequest)]
    assert len(keys) == 4
    assert sum(int(k[1:]) < 10 for k in keys) == 2
