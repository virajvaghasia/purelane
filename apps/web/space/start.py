"""Start the Purelane demo Space: download one pinned model revision, check it, serve the app.

Settings (Space variables and secrets):
- ``PURELANE_MODEL_REPO``: the model repo id (required).
- ``PURELANE_MODEL_REVISION``: the full 40-character commit of that repo (required; a branch
  name is refused, so a push to the model repo never changes the live demo by itself).
- ``HF_TOKEN``: a read token, while the model repo is private.
"""

from __future__ import annotations

import importlib
import os
import re
import sys
from pathlib import Path
from typing import Any

# A fast fp32 export: the detector, its head, the T encoder beside it, and the parity record.
NEEDED = (
    "model.onnx",
    "head.onnx",
    "detector.json",
    "tokenizer.json",
    "parity.json",
    "embedder/model.onnx",
    "embedder/embedder.json",
)
MODEL_DIR = Path.home() / "model"


def main() -> int:
    repo = os.environ.get("PURELANE_MODEL_REPO", "")
    revision = os.environ.get("PURELANE_MODEL_REVISION", "")
    if not repo or not re.fullmatch(r"[0-9a-f]{40}", revision):
        print(
            "start: set PURELANE_MODEL_REPO and a 40-character PURELANE_MODEL_REVISION",
            file=sys.stderr,
        )
        return 2
    hub: Any = importlib.import_module("huggingface_hub")
    path = Path(hub.snapshot_download(repo, revision=revision, local_dir=MODEL_DIR))
    missing = [name for name in NEEDED if not (path / name).is_file()]
    if missing or any(path.rglob("*int8*")):
        # ADR-0035: fp32 only; an int8 file here means the wrong export was uploaded.
        print(
            f"start: bad checkpoint in {repo}@{revision}: missing {missing} or int8 present",
            file=sys.stderr,
        )
        return 2
    env = dict(
        os.environ,
        PURELANE_WEB_CHECKPOINT=str(path),
        HF_HUB_OFFLINE="1",
        TRANSFORMERS_OFFLINE="1",
        # The About page names what a visitor can look up: the model repo at this commit.
        PURELANE_WEB_MODEL_NAME=f"{repo.rsplit('/', 1)[-1]}@{revision[:7]}",
    )
    env.pop("HF_TOKEN", None)  # the app never needs it
    port = os.environ.get("PORT", "7860")
    # A Space must listen on every interface; the app allows it only with PURELANE_WEB_PUBLIC.
    argv = ["purelane-web", "serve", "--host", "0.0.0.0", "--port", port]  # noqa: S104  # nosec B104
    os.execvpe(argv[0], argv, env)  # noqa: S606  # nosec B606


if __name__ == "__main__":
    raise SystemExit(main())
