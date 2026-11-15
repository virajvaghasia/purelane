"""Helpers shared by the ``purelane-bench`` command modules."""

from __future__ import annotations

import os


def git_sha() -> str:
    """This checkout's commit; PURELANE_GIT_SHA wins (containers have no git)."""
    # Runs git only, with fixed arguments.
    import subprocess  # nosec B404

    if env := os.environ.get("PURELANE_GIT_SHA"):
        return env
    try:
        return subprocess.run(  # nosec B603 B607
            ["git", "rev-parse", "HEAD"],  # noqa: S607
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"
