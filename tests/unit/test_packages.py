"""Both workspace packages install, import and report a version."""

import re

import purelane
import purelane_bench

SEMVER = re.compile(r"^\d+\.\d+\.\d+([.-].+)?$")


def test_purelane_reports_semver_version() -> None:
    assert SEMVER.match(purelane.__version__)


def test_purelane_bench_reports_semver_version() -> None:
    assert SEMVER.match(purelane_bench.__version__)
