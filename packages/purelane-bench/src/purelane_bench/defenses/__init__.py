"""Defenses evaluated by the benchmark. Every entry in ``REGISTRY`` must pass the contract suite."""

from __future__ import annotations

from collections.abc import Callable

from purelane_bench.defenses.base import Defense
from purelane_bench.defenses.no_defense import NoDefense

REGISTRY: dict[str, Callable[[], Defense]] = {
    NoDefense.name: NoDefense,
}

__all__ = ["REGISTRY"]
