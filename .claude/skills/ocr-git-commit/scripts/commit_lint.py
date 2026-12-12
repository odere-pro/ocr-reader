"""Lint the ocr-reader rules of commit messages that the kit lints do not hold.

The kit `devkit_lints.commit_lint` checks the header, type, scope, subject words, blank line 2, trailers and PII.
The kit `devkit_lints.ste_commit` checks the subject mood and full stop. This script adds: a lower-case subject,
a body of `- item` lines with 40 words in all, no plan ids, and in a range the author and committer identity
from `git config`. `make commit-lint` runs all three.

Usage:
  uv run python .claude/skills/ocr-git-commit/scripts/commit_lint.py --file tmp/commit-msg.txt
  uv run python .claude/skills/ocr-git-commit/scripts/commit_lint.py --range main..HEAD

Prints JSON `{"ok": bool, "problems": [{"commit", "code", "message", "fix"}]}`. Exit 0 ok, 1 problems, 2 bad usage.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

BODY_WORDS = 40
HEADER = re.compile(r"^[a-z]+(?:\([^)]*\))?!?: (?P<subject>\S.*)$")
TRAILER = re.compile(r"^[A-Za-z][A-Za-z0-9-]*: \S")
PLAN_ID = re.compile(r"\b(TODO-\d|(?:QA-)?(?:W\d|R\d+b?|RF|G|H|M|L)-\d+[a-z]?)\b")


@dataclass(frozen=True)
class Problem:
    commit: str
    code: str
    message: str
    fix: str


def lint_message(text: str, commit: str = "message") -> list[Problem]:
    """Every ocr-reader problem with one message, or none. A header the kit rejects is left to the kit."""
    lines = text.rstrip("\n").split("\n")
    out: list[Problem] = []
    match = HEADER.match(lines[0])
    if match and match["subject"][0].isupper():
        out.append(Problem(commit, "subject_case", "subject starts upper case", "start with a lower-case verb"))
    body = [line for line in lines[2:] if line.strip() and not TRAILER.match(line)]
    out += [Problem(commit, "body_not_items", f"body line {line!r}", "write each body line as '- item'")
            for line in body if not line.startswith("- ")]  # fmt: skip
    if sum(len(line.split()) for line in body) > BODY_WORDS:
        out.append(Problem(commit, "body_too_long", f"body over {BODY_WORDS} words", "keep one short item per change"))
    if found := PLAN_ID.search(text):
        out.append(
            Problem(commit, "plan_id", f"{found.group(0)!r} in the message", "describe the change, not the plan row")
        )
    return out


def configured_identity(root: Path) -> str:
    """`Name <email>` from the git config of `root`."""
    values = []
    for key in ("user.name", "user.email"):
        value = subprocess.run(  # noqa: S603  # fixed argv, no shell
            ["git", "-C", str(root), "config", "--default", "", "--get", key],  # noqa: S607
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        if not value:
            raise ValueError(f"git config {key} is not set")
        values.append(value)
    return f"{values[0]} <{values[1]}>"


def lint_range(rev_range: str, root: Path) -> list[Problem]:
    """Every problem in the commits of `rev_range`: messages, plus the author and committer identity."""
    expected = configured_identity(root)
    fmt = "%H%x1f%an <%ae>%x1f%cn <%ce>%x1f%B%x1e"
    raw = subprocess.run(  # noqa: S603  # fixed argv, no shell
        ["git", "-C", str(root), "log", "--no-merges", f"--format={fmt}", rev_range],  # noqa: S607
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    out: list[Problem] = []
    for record in filter(str.strip, raw.split("\x1e")):
        sha, author, committer, body = record.strip("\n").split("\x1f", 3)
        short = sha[:7]
        for who in {author, committer} - {expected}:
            out.append(Problem(short, "identity", f"commit by {who!r}", f"commit as {expected!r}"))
        out += lint_message(body, short)
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--file", type=Path, help="message file, or - for stdin")
    group.add_argument("--range", dest="rev_range", help="git revision range, as main..HEAD")
    parser.add_argument("--root", type=Path, default=Path.cwd(), help="the repo (default: current folder)")
    args = parser.parse_args(argv)
    if args.rev_range:
        try:
            problems = lint_range(args.rev_range, args.root)
        except subprocess.CalledProcessError as exc:
            print(json.dumps({"ok": False, "error": exc.stderr.strip()}))
            return 2
        except ValueError as exc:
            print(json.dumps({"ok": False, "error": str(exc)}))
            return 2
    else:
        text = sys.stdin.read() if str(args.file) == "-" else args.file.read_text(encoding="utf-8")
        problems = lint_message(text)
    print(json.dumps({"ok": not problems, "problems": [asdict(p) for p in problems]}, indent=2))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
