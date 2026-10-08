from __future__ import annotations

import sys
from types import SimpleNamespace

import pytest

from purelane.device import pick_device


def _torch(cuda: bool) -> SimpleNamespace:
    return SimpleNamespace(cuda=SimpleNamespace(is_available=lambda: cuda))


@pytest.mark.parametrize(("cuda", "expected"), [(True, "cuda"), (False, "cpu")])
def test_the_gpu_is_used_when_visible(
    monkeypatch: pytest.MonkeyPatch, cuda: bool, expected: str
) -> None:
    monkeypatch.delenv("PURELANE_DEVICE", raising=False)
    monkeypatch.setitem(sys.modules, "torch", _torch(cuda))
    assert pick_device() == expected


def test_the_environment_overrides_detection(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PURELANE_DEVICE", "cuda:1")
    monkeypatch.setitem(sys.modules, "torch", _torch(False))
    assert pick_device() == "cuda:1"


def test_an_explicit_device_wins(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PURELANE_DEVICE", "cuda:1")
    assert pick_device("cpu") == "cpu"
