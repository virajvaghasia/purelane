"""Kaggle job packaging (infra/kaggle/prepare.py) and the on-Kaggle runner (kaggle_run.py)."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).parents[2]
SHA = "0e9e39f249a16976918f6564b8830bc894c89659"


def load(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, ROOT / "infra" / "kaggle" / f"{name}.py")
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def requests_file(tmp_path: Path) -> Path:
    path = tmp_path / "chat_requests.jsonl"
    path.write_text(
        '{"key": "a|d", "messages": [{"role": "user", "content": "q"}], "max_new_tokens": 8}\n',
        encoding="utf-8",
    )
    return path


def test_slugs_follow_kaggle_rules() -> None:
    prepare = load("prepare")
    assert prepare.slug("PL Generate G1 / val_calib!") == "pl-generate-g1-val-calib"
    with pytest.raises(ValueError, match="slug"):
        prepare.slug("ab")


@pytest.mark.parametrize(("accelerator", "dtype", "tp"), [("NvidiaTeslaT4", "float16", 2)])
def test_prepare_job_builds_a_private_dataset_and_gpu_kernel(
    tmp_path: Path, accelerator: str, dtype: str, tp: int
) -> None:
    prepare = load("prepare")
    data, kernel = prepare.prepare_job(
        out=tmp_path / "jobs",
        username="virajv",
        job="pl-generate-g1",
        model="meta-llama/Llama-3.1-8B-Instruct",
        revision=SHA,
        requests=requests_file(tmp_path),
        accelerator=accelerator,
    )
    for name in ("chat.py", "gen.lock", "chat_requests.jsonl", "job.json", "dataset-metadata.json"):
        assert (data / name).exists(), name
    job = json.loads((data / "job.json").read_text(encoding="utf-8"))
    assert (job["dtype"], job["tensor_parallel_size"], job["revision"]) == (dtype, tp, SHA)
    dmeta = json.loads((data / "dataset-metadata.json").read_text(encoding="utf-8"))
    assert dmeta["id"] == "virajv/pl-generate-g1-data"
    assert len(dmeta["licenses"]) == 1
    kmeta = json.loads((kernel / "kernel-metadata.json").read_text(encoding="utf-8"))
    assert kmeta["is_private"] == "true"
    assert kmeta["enable_gpu"] == "true"
    assert kmeta["enable_internet"] == "true"
    assert kmeta["machine_shape"] == accelerator
    assert kmeta["dataset_sources"] == ["virajv/pl-generate-g1-data"]
    assert kmeta["kernel_type"] == "script"
    assert (kernel / kmeta["code_file"]).exists()


def test_prepare_job_refuses_unpinned_models(tmp_path: Path) -> None:
    prepare = load("prepare")
    with pytest.raises(ValueError, match="revision"):
        prepare.prepare_job(
            out=tmp_path,
            username="virajv",
            job="pl-job",
            model="org/m",
            revision="main",
            requests=requests_file(tmp_path),
            accelerator="NvidiaTeslaT4",
        )


def test_l4_is_not_offered(tmp_path: Path) -> None:
    # Kaggle ran an NvidiaL4 kernel on CPU without a GPU (2026-10-05), so it is refused.
    prepare = load("prepare")
    assert "NvidiaL4" not in prepare.PLATFORMS


def test_engine_options_flow_into_the_job_and_the_command(tmp_path: Path) -> None:
    prepare = load("prepare")
    run = load("kaggle_run")
    data, _ = prepare.prepare_job(
        out=tmp_path / "jobs",
        username="virajv",
        job="pl-label",
        model="org/m",
        revision=SHA,
        requests=requests_file(tmp_path),
        accelerator="NvidiaTeslaT4",
        attention_backend="FLEX_ATTENTION",
        text_only=True,
        max_triton_tile=16,
    )
    job = json.loads((data / "job.json").read_text(encoding="utf-8"))
    assert job["attention_backend"] == "FLEX_ATTENTION"
    assert job["text_only"] is True
    chat = run.commands(job, data, tmp_path / "work", tmp_path / "venv")[-1]
    assert chat[chat.index("--attention-backend") + 1] == "FLEX_ATTENTION"
    assert "--text-only" in chat
    assert chat[chat.index("--max-triton-tile") + 1] == "16"


def test_runner_finds_the_job_and_plans_the_locked_install(tmp_path: Path) -> None:
    run = load("kaggle_run")
    job_dir = tmp_path / "input" / "pl-job-data"
    job_dir.mkdir(parents=True)
    job = {
        "model": "org/m",
        "revision": SHA,
        "dtype": "float16",
        "tensor_parallel_size": 2,
        "max_model_len": 4096,
    }
    (job_dir / "job.json").write_text(json.dumps(job), encoding="utf-8")
    assert run.find_job_dir(tmp_path / "input") == job_dir
    cmds = run.commands(job, job_dir, tmp_path / "work", tmp_path / "venv")
    flat = [" ".join(c) for c in cmds]
    assert any("uv venv --python 3.12" in c for c in flat)
    assert any("--require-hashes" in c and "gen.lock" in c for c in flat)
    chat = cmds[-1]
    assert chat[1].endswith("chat.py")
    assert chat[chat.index("--dtype") + 1] == "float16"
    assert chat[chat.index("--tensor-parallel-size") + 1] == "2"
    assert chat[chat.index("--revision") + 1] == SHA


def test_runner_without_a_job_is_an_error(tmp_path: Path) -> None:
    run = load("kaggle_run")
    with pytest.raises(FileNotFoundError, match=r"job\.json"):
        run.find_job_dir(tmp_path)


def test_hf_token_is_optional_outside_kaggle() -> None:
    assert load("kaggle_run").hf_token() is None


def test_runner_finds_datasets_mounted_under_owner_folders(tmp_path: Path) -> None:
    run = load("kaggle_run")
    nested = tmp_path / "datasets" / "virajmv" / "pl-job-data"
    nested.mkdir(parents=True)
    (nested / "job.json").write_text("{}", encoding="utf-8")
    assert run.find_job_dir(tmp_path) == nested


def test_missing_job_error_lists_what_is_mounted(tmp_path: Path) -> None:
    run = load("kaggle_run")
    (tmp_path / "some-other-dataset").mkdir()
    with pytest.raises(FileNotFoundError, match="some-other-dataset"):
        run.find_job_dir(tmp_path)


LOCK = f"""\
# header comment
numpy==2.0.0 \\
    --hash=sha256:aa
    # via -r piarena.in
piarena @ git+https://github.com/sleeepeer/PIArena@{SHA}
    # via -r piarena.in
rich==13.0.0 \\
    --hash=sha256:bb
"""


def test_split_lock_moves_git_pins_out_of_the_hashed_lock() -> None:
    prepare = load("prepare")
    hashed, vcs = prepare.split_lock(LOCK)
    assert "piarena @" not in hashed
    assert "numpy==2.0.0" in hashed
    assert "--hash=sha256:bb" in hashed
    assert vcs == [f"piarena @ git+https://github.com/sleeepeer/PIArena@{SHA}"]


def test_split_lock_refuses_git_lines_without_a_full_commit() -> None:
    prepare = load("prepare")
    with pytest.raises(ValueError, match="commit"):
        prepare.split_lock("x @ git+https://github.com/o/x@main\n")


def contexts_jsonl(tmp_path: Path) -> Path:
    path = tmp_path / "contexts.jsonl"
    path.write_text('{"query": "q", "passages": [{"text": "p"}]}\n', encoding="utf-8")
    return path


def test_prepare_piarena_job_packages_the_baseline_environment(tmp_path: Path) -> None:
    prepare = load("prepare")
    data, kernel = prepare.prepare_piarena_job(
        out=tmp_path / "jobs",
        username="virajv",
        job="pl-pisan-smoke",
        defense="pisanitizer",
        contexts=contexts_jsonl(tmp_path),
        revision=SHA,
        accelerator="NvidiaTeslaT4",
        limit=5,
    )
    names = ("contexts.jsonl", "run_defense.py", "piarena-hashed.lock", "piarena-vcs.txt")
    for name in (*names, "job.json", "dataset-metadata.json"):
        assert (data / name).exists(), name
    assert "piarena @ git+" not in (data / "piarena-hashed.lock").read_text(encoding="utf-8")
    assert "PIArena@" in (data / "piarena-vcs.txt").read_text(encoding="utf-8")
    job = json.loads((data / "job.json").read_text(encoding="utf-8"))
    assert job == {
        "kind": "piarena",
        "defense": "pisanitizer",
        "config": {},
        "revision": SHA,
        "dtype": "float16",
        "limit": 5,
    }
    kmeta = json.loads((kernel / "kernel-metadata.json").read_text(encoding="utf-8"))
    assert kmeta["is_private"] == "true"
    assert kmeta["dataset_sources"] == ["virajv/pl-pisan-smoke-data"]
    with pytest.raises(ValueError, match="revision"):
        prepare.prepare_piarena_job(
            out=tmp_path,
            username="virajv",
            job="pl-job",
            defense="pisanitizer",
            contexts=contexts_jsonl(tmp_path),
            revision="main",
            accelerator="NvidiaTeslaT4",
        )


def test_runner_plans_a_piarena_job(tmp_path: Path) -> None:
    run = load("kaggle_run")
    job = {
        "kind": "piarena",
        "defense": "pisanitizer",
        "config": {"threshold": 0.01},
        "revision": SHA,
        "dtype": "float16",
        "limit": 5,
    }
    cmds = run.commands(job, tmp_path, tmp_path / "work", tmp_path / "venv")
    flat = [" ".join(c) for c in cmds]
    assert any("--require-hashes" in c and "piarena-hashed.lock" in c for c in flat)
    assert any("--no-deps" in c and "piarena-vcs.txt" in c for c in flat)
    assert not any("gen.lock" in c for c in flat)
    cmd = cmds[-1]
    assert cmd[1].endswith("run_defense.py")
    assert cmd[cmd.index("--defense") + 1] == "pisanitizer"
    assert json.loads(cmd[cmd.index("--config") + 1]) == {"threshold": 0.01}
    assert cmd[cmd.index("--out") + 1] == str(tmp_path / "work" / "piarena-pisanitizer")
    assert cmd[cmd.index("--model-revision") + 1] == SHA
    assert cmd[cmd.index("--dtype") + 1] == "float16"
    assert cmd[cmd.index("--limit") + 1] == "5"
