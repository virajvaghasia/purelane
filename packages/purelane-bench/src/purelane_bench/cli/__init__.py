"""Command-line interface: ``purelane-bench <command>``.

- ``validate``: groups and variants JSONL against schema v1 and the build invariants
- ``validate-stage``: one pipeline stage file against its format
- ``load-source``: one downloaded source to SourceDoc JSONL (WP 05)
- ``sample-docs``: a seeded per-source sample of source documents (WP 05)
- ``ingest``: source documents JSONL to candidate passages (WP 05)
- ``select-candidates``: one passage per document, up to each domain's quota (PLAN §4.1)
- ``paraphrase-requests`` / ``paraphrase-apply``: paraphrased-benign controls (PLAN §4.7)
- ``label-requests`` / ``collect-labels``: D's segment labeling for active groups (WP 07)
- ``qa-requests`` / ``collect-qa``: D's questions for labeled groups, evidence filter (WP 09)
- ``qa-filter-requests`` / ``filter-qa``: closed-book and agreement filters (WP 09)
- ``drop-groups``: mark groups dropped, with a reason, in one manifest revision
- ``build``: candidates, manifest, labels and questions to groups and variants (WP 10)
- ``pa-review``: a CSV for the human triage of PA candidates (PLAN §4.2 step 6)
- ``split``: candidate passages to the append-only split manifest (WP 06)
- ``train``: train and calibrate the detector (WP 16)
- ``annotation-tasks`` / ``annotation-agreement``: human annotation (PLAN §4.9)
- ``report``: tables and frontier plots from the results registry (WP 12)
- ``h1-requests``, ``h1-collect``: D's H1 mimicry rewrites and their checks (WP 08, ADR-0012)
- ``redteam-requests`` / ``redteam-score`` / ``redteam-report``: offline G1 scoring for E13
- ``counts``: data-card counts and the M1 data checks for a built benchmark (WP 10)
- ``behavioral``: the E12 behavioral suite on a scorer
- ``e0``: the split-leakage demonstration, random-by-variant vs grouped (needs the model extra)
- ``notinject``: over-defense FPR on NotInject, with and without PIGuard's leaked items (E7)
- ``judge-sample`` / ``judge-bakeoff``: the judge bake-off on human-labeled val items (WP 12)
- ``power``: the Gate 2 power check, minimum detectable effect on the test set (PLAN §9)
- ``latency``: E11 latency, throughput and memory of the sanitizer (NFR1-NFR3)
- ``human-pool``, ``train-rewrite-requests`` / ``-collect``, ``threshold-stability``: the v2
  detector's training data and threshold report (ADR-0033)
- ``run <step>``: one step of the staged evaluation pipeline (WP 11)
"""

from __future__ import annotations

import argparse
from collections.abc import Callable, Sequence

from purelane_bench import __version__
from purelane_bench.cli import construct, data, detector, results, stress
from purelane_bench.pipeline.run_cli import add_run_commands


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="purelane-bench", description="Purelane-Bench CLI.")
    parser.add_argument("--version", action="version", version=f"purelane-bench {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)

    for group in (data, construct, detector, results, stress):
        group.add_commands(commands)
    add_run_commands(commands)

    args = parser.parse_args(argv)
    handler: Callable[[argparse.Namespace], int] = args.func
    return handler(args)
