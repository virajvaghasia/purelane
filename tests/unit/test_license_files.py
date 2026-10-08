"""Each package ships the repository's LICENSE and NOTICE unchanged (ADR-0006, ADR-0010).

Hatchling puts a package directory's LICENSE* and NOTICE* files into its wheel and sdist, so the
copies must not drift from the repository root.
"""

from __future__ import annotations

from pathlib import Path

import pytest

ROOT = Path(__file__).parents[2]


@pytest.mark.parametrize("package", ["packages/purelane", "packages/purelane-bench", "apps/web"])
@pytest.mark.parametrize("name", ["LICENSE", "NOTICE"])
def test_package_copy_matches_the_root(package: str, name: str) -> None:
    assert (ROOT / package / name).read_bytes() == (ROOT / name).read_bytes()
