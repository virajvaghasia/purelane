"""Check commit messages against PLAN §12.7.

Rules:
- the header follows Conventional Commits and is at most 72 characters;
- a blank line separates the header from the body;
- every commit carries a DCO ``Signed-off-by`` trailer with a GitHub noreply address;
- nothing credits an AI tool: no tool ``Co-authored-by`` trailers, no ``Assisted-by`` /
  ``Generated-by`` / ``AI-*`` trailers, no "Generated with ..." footers.

Used as the pre-commit ``commit-msg`` hook and in CI for every commit of a pull request.
``--attribution-only`` applies only the last rule (for PR titles and descriptions).
"""

from __future__ import annotations

import argparse
import re
import sys
from collections.abc import Sequence
from pathlib import Path

MAX_HEADER = 72
TYPES = (
    "build", "chore", "ci", "docs", "feat", "fix", "perf", "refactor", "revert", "style", "test",
)  # fmt: skip
HEADER_RE = re.compile(rf"^(?:{'|'.join(TYPES)})(?:\([a-z0-9][a-z0-9._/-]*\))?!?: \S.*$")
AUTOSQUASH_RE = re.compile(r"^(?:fixup|squash|amend)! ")
MERGE_RE = re.compile(r'^(?:Merge |Revert ")')
SCISSORS = "# ------------------------ >8 ------------------------"

SIGNOFF_KEY_RE = re.compile(r"^signed-off-by\s*:", re.IGNORECASE)
SIGNOFF_RE = re.compile(r"^Signed-off-by: [^<>\n]+ <[^<>@\s]+@[^<>\s]+>$")
NOREPLY_SUFFIX = "@users.noreply.github.com>"

TOOL_RE = re.compile(
    r"\b(?:claude|anthropic|copilot|chatgpt|openai|gpt-?\d|gemini|cursor|codex|devin|aider"
    r"|tabnine|codeium|windsurf|cody|codewhisperer|amazon q|llm|ai)\b|\[bot\]",
    re.IGNORECASE,
)
CO_AUTHOR_RE = re.compile(r"^co-authored-by\s*:", re.IGNORECASE)
BANNED_TRAILER_RE = re.compile(r"^(?:assisted-by|generated-by|ai-[\w-]*)\s*:", re.IGNORECASE)
CREDIT_RE = re.compile(
    r"\b(?:generated|written|created|made|produced|authored)\b.*\b(?:with|by|using)\b",
    re.IGNORECASE,
)
ROBOT = "\N{ROBOT FACE}"


def _strip_git_comments(text: str) -> list[str]:
    """Drop everything below git's scissors line and every ``#`` comment line."""
    head = text.split(SCISSORS, 1)[0]
    return [line.rstrip() for line in head.splitlines() if not line.startswith("#")]


def _attribution_errors(lines: Sequence[str]) -> list[str]:
    errors: list[str] = []
    for n, line in enumerate(lines, start=1):
        stripped = line.strip()
        is_tool_co_author = CO_AUTHOR_RE.match(stripped) and TOOL_RE.search(stripped)
        is_tool_credit = ROBOT in stripped or (
            CREDIT_RE.search(stripped) and TOOL_RE.search(stripped)
        )
        if is_tool_co_author or BANNED_TRAILER_RE.match(stripped) or is_tool_credit:
            errors.append(f"line {n}: AI-tool attribution is not allowed: {stripped!r}")
    return errors


def _header_errors(lines: Sequence[str]) -> list[str]:
    header = lines[0]
    errors: list[str] = []
    if not MERGE_RE.match(header):
        subject = header
        while AUTOSQUASH_RE.match(subject):
            subject = AUTOSQUASH_RE.sub("", subject, count=1)
        if not HEADER_RE.match(subject):
            errors.append(
                f"header {header!r} is not Conventional Commits: "
                f"'<type>(<scope>)!: <description>' with type in {', '.join(TYPES)}"
            )
    if len(header) > MAX_HEADER:
        errors.append(f"header is {len(header)} characters; the limit is {MAX_HEADER}")
    if len(lines) > 1 and lines[1].strip():
        errors.append("a blank line must separate the header from the body")
    return errors


def _signoff_errors(lines: Sequence[str]) -> list[str]:
    signoffs = [line.strip() for line in lines if SIGNOFF_KEY_RE.match(line.strip())]
    if not signoffs:
        return ["missing 'Signed-off-by:' trailer (commit with `git commit -s`)"]
    errors: list[str] = []
    for line in signoffs:
        if not SIGNOFF_RE.match(line):
            errors.append(f"malformed Signed-off-by trailer {line!r}; expected 'Name <email>'")
        elif not line.endswith(NOREPLY_SUFFIX):
            errors.append(f"Signed-off-by must use your GitHub noreply email: {line!r}")
    return errors


def check_message(text: str, *, attribution_only: bool = False) -> list[str]:
    """Return every rule violation in ``text``; an empty list means the message passes."""
    if attribution_only:
        return _attribution_errors(text.splitlines())
    lines = _strip_git_comments(text)
    while lines and not lines[-1]:
        lines.pop()
    while lines and not lines[0]:
        lines.pop(0)
    if not lines:
        return ["commit message is empty"]
    return [*_header_errors(lines), *_signoff_errors(lines), *_attribution_errors(lines)]


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("files", nargs="+", type=Path, help="files holding a commit message")
    parser.add_argument(
        "--attribution-only",
        action="store_true",
        help="only check for AI-tool attribution (for PR titles and descriptions)",
    )
    args = parser.parse_args(argv)
    files: list[Path] = args.files
    failed = False
    for path in files:
        errors = check_message(
            path.read_text(encoding="utf-8"), attribution_only=bool(args.attribution_only)
        )
        for error in errors:
            print(f"{path}: {error}", file=sys.stderr)
        failed = failed or bool(errors)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
