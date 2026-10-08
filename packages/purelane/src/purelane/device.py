"""Where the torch models run: an explicit device, else ``PURELANE_DEVICE``, else the GPU when
one is visible, else the CPU."""

from __future__ import annotations

import importlib
import os
from typing import Any


def pick_device(device: str | None = None) -> str:
    if device:
        return device
    if env := os.environ.get("PURELANE_DEVICE"):
        return env
    torch: Any = importlib.import_module("torch")
    return "cuda" if torch.cuda.is_available() else "cpu"
