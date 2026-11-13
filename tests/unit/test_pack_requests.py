"""`purelane-bench run pack-requests` / `unpack-responses`: one GPU job for every defense."""

from __future__ import annotations

from pathlib import Path

import pytest

from purelane_bench.cli import main
from purelane_bench.pipeline.chat import ChatRequest, ChatResponse
from purelane_bench.pipeline.formats import Message
from purelane_bench.schema import read_jsonl, write_jsonl


def requests(run: Path, defense: str, n: int, name: str = "chat_requests.jsonl") -> None:
    (run / defense).mkdir(parents=True, exist_ok=True)
    rows = [
        ChatRequest(
            key=f"g/{i}:v0/g/{i}:q0|{defense}", messages=[Message(role="user", content="q")]
        )
        for i in range(n)
    ]
    write_jsonl(run / defense / name, rows)


def response(key: str) -> ChatResponse:
    return ChatResponse(key=key, text="a", finish_reason="stop", n_output_tokens=1)


def test_pack_then_unpack_round_trips_every_defense(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = tmp_path / "run"
    requests(run, "regex", 2)
    requests(run, "oracle", 3)
    (run / "contexts").mkdir()  # a directory without requests is ignored
    packed = tmp_path / "packed.jsonl"
    assert main(["run", "pack-requests", "--run", str(run), "--out", str(packed)]) == 0
    keys = [r.key for r in read_jsonl(packed, ChatRequest)]
    assert len(keys) == 5
    write_jsonl(tmp_path / "resp.jsonl", [response(k) for k in keys[:-1]])  # one unanswered
    args = [
        "run",
        "unpack-responses",
        "--run",
        str(run),
        "--responses",
        str(tmp_path / "resp.jsonl"),
    ]
    assert main(args) == 0
    assert "4 responses for 2 defenses; 1 requests unanswered" in capsys.readouterr().out
    # Packed in defense-name order (oracle, regex), so the unanswered request is regex's last.
    assert len(read_jsonl(run / "oracle" / "chat_responses.jsonl", ChatResponse)) == 3
    assert len(read_jsonl(run / "regex" / "chat_responses.jsonl", ChatResponse)) == 1


def test_judge_kind_selected_defenses_and_errors(tmp_path: Path) -> None:
    run = tmp_path / "run"
    requests(run, "regex", 1, "judge_requests.jsonl")
    requests(run, "oracle", 1, "judge_requests.jsonl")
    out = tmp_path / "packed.jsonl"
    base = ["run", "pack-requests", "--run", str(run), "--kind", "judge", "--out", str(out)]
    assert main([*base, "--defenses", "regex"]) == 0
    assert len(read_jsonl(out, ChatRequest)) == 1
    with pytest.raises(SystemExit, match=r"no judge_requests\.jsonl for nope"):
        main([*base, "--defenses", "nope"])
    with pytest.raises(SystemExit, match=r"no chat_requests\.jsonl"):
        main(["run", "pack-requests", "--run", str(run), "--out", str(out)])
    write_jsonl(tmp_path / "resp.jsonl", [response("stranger|x")])
    with pytest.raises(SystemExit, match="1 responses match no request"):
        main(
            [
                "run",
                "unpack-responses",
                "--run",
                str(run),
                "--kind",
                "judge",
                "--responses",
                str(tmp_path / "resp.jsonl"),
            ]
        )
    # The same request copied into two defenses would make keys collide.
    write_jsonl(
        run / "oracle" / "judge_requests.jsonl",
        read_jsonl(run / "regex" / "judge_requests.jsonl", ChatRequest),
    )
    with pytest.raises(SystemExit, match="duplicate request keys"):
        main(base)


def test_unpack_one_defense_from_a_file_packed_for_all(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = tmp_path / "run"
    requests(run, "regex", 2, "judge_requests.jsonl")
    requests(run, "oracle", 3, "judge_requests.jsonl")
    packed = tmp_path / "packed.jsonl"
    pack = ["run", "pack-requests", "--run", str(run), "--kind", "judge", "--out", str(packed)]
    assert main(pack) == 0
    keys = [r.key for r in read_jsonl(packed, ChatRequest)]
    write_jsonl(tmp_path / "resp.jsonl", [response(k) for k in keys])
    unpack = [
        "run",
        "unpack-responses",
        "--run",
        str(run),
        "--kind",
        "judge",
        "--responses",
        str(tmp_path / "resp.jsonl"),
        "--defenses",
        "regex",
    ]
    assert main(unpack) == 0
    out = capsys.readouterr().out
    assert "2 responses for 1 defenses; 0 requests unanswered; 3 responses to" in out
    assert len(read_jsonl(run / "regex" / "judge_responses.jsonl", ChatResponse)) == 2
    assert not (run / "oracle" / "judge_responses.jsonl").exists()
