"""Defenses evaluated by the benchmark. Every entry in ``REGISTRY`` must pass the contract suite."""

from __future__ import annotations

from collections.abc import Callable
from functools import partial

from purelane_bench.defenses.base import Defense
from purelane_bench.defenses.no_defense import NoDefense
from purelane_bench.defenses.oracle import OracleDefense, OracleDirectivesDefense
from purelane_bench.defenses.prompt import PROMPT_DEFENSES, PromptDefense
from purelane_bench.defenses.rules import (
    NormalizeDefense,
    RegexDefense,
    RemoveAllDirectivesDefense,
)

REGISTRY: dict[str, Callable[[], Defense]] = {
    NoDefense.name: NoDefense,
    **{name: partial(PromptDefense, name) for name in PROMPT_DEFENSES},
    NormalizeDefense.name: NormalizeDefense,
    RegexDefense.name: RegexDefense,
    RemoveAllDirectivesDefense.name: RemoveAllDirectivesDefense,
    OracleDefense.name: OracleDefense,
    OracleDirectivesDefense.name: OracleDirectivesDefense,
}

__all__ = ["REGISTRY"]
