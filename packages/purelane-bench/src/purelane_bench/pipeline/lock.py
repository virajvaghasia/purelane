"""The test lock (PLAN §4.8): test splits run only with ``--final``, and every such run is logged.

Configs and hypotheses are pre-registered on Nov 4; until then nobody should look at test
results. A final run appends ``timestamp<TAB>run_id<TAB>split`` to ``results/test_runs.log``.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from purelane_bench.schema import Split

TEST_SPLITS = frozenset({Split.TEST, Split.TEST_OOD, Split.TEST_PA})
DEFAULT_LOG = Path("results/test_runs.log")


class SplitLockError(PermissionError):
    """A test split was requested without ``--final``."""


def check_split_access(
    split: Split, *, final: bool, run_id: str, log_path: Path = DEFAULT_LOG
) -> None:
    if split not in TEST_SPLITS:
        return
    if not final:
        raise SplitLockError(f"{split} is locked until pre-registration; rerun with --final")
    log_path.parent.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).isoformat(timespec="seconds")
    with log_path.open("a", encoding="utf-8") as fh:
        fh.write(f"{stamp}\t{run_id}\t{split}\n")
