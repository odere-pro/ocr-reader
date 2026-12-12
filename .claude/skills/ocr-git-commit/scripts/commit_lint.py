"""Lint ocr-reader commit messages and history: `type(scope): subject`, `- item` body, no trailers, no plan ids or PII.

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

TYPES = ("feat", "fix", "docs", "refactor", "test", "chore", "build", "ci", "perf", "revert")
SUBJECT_WORDS = 20
BODY_WORDS = 40
HEADER = re.compile(r"^(?P<type>[a-z]+)\((?P<scope>[a-z0-9-]+)\): (?P<subject>\S.*)$")
TRAILER = re.compile(r"^[A-Za-z][A-Za-z0-9-]*: \S")
NOT_TENSE = frozenset({"bring", "embed", "exceed", "feed", "need", "proceed", "seed", "shed", "speed", "string",
                       "succeed", "address", "pass", "process", "focus", "bias"})  # fmt: skip
"""Imperative verbs that end like a past tense, a gerund or a third person."""
PLAN_ID = re.compile(r"\b(TODO-\d|(?:QA-)?(?:W\d|R\d+b?|RF|G|H|M|L)-\d+[a-z]?)\b")
PII = re.compile(r"[\w.+-]+@(?!example\.com\b)[\w-]+\.[\w.]+|/Users/\w+|/home/\w+|\b\d{6}(?:\d{2})?[-+]\d{4}\b")


@dataclass(frozen=True)
class Problem:
    commit: str
    code: str
    message: str
    fix: str


def lint_message(text: str, commit: str = "message") -> list[Problem]:
    """Every problem with one message, or none."""
    lines = text.rstrip("\n").split("\n")
    out = _header(lines[0], commit)
    if len(lines) > 1 and lines[1].strip():
        out.append(Problem(commit, "no_blank_line", "line 2 is not blank", "leave one blank line after the header"))
    body = [line for line in lines[2:] if line.strip()]
    for line in body:
        if TRAILER.match(line):
            out.append(Problem(commit, "trailer", f"trailer {line!r}", "drop it: commits carry no trailers"))
        elif not line.startswith("- "):
            out.append(Problem(commit, "body_not_items", f"body line {line!r}", "write each body line as '- item'"))
    if sum(len(line.split()) for line in body) > BODY_WORDS:
        out.append(Problem(commit, "body_too_long", f"body over {BODY_WORDS} words", "keep one short item per change"))
    for rx, code, fix in ((PLAN_ID, "plan_id", "describe the change, not the plan row"),
                          (PII, "pii", "remove the address, path or national id")):  # fmt: skip
        if match := rx.search(text):
            out.append(Problem(commit, code, f"{match.group(0)!r} in the message", fix))
    return out


def _header(header: str, commit: str) -> list[Problem]:
    match = HEADER.match(header)
    if not match:
        fix = "write it as 'feat(readers): add the MT940 reader'"
        return [Problem(commit, "bad_header", f"header {header!r}", fix)]
    out: list[Problem] = []
    if match["type"] not in TYPES:
        out.append(Problem(commit, "bad_type", f"type {match['type']!r}", f"use one of {', '.join(TYPES)}"))
    subject = match["subject"]
    words = subject.split()
    if len(words) > SUBJECT_WORDS:
        out.append(Problem(commit, "subject_too_long", f"{len(words)} words", f"keep it to {SUBJECT_WORDS} words"))
    if subject.endswith("."):
        out.append(Problem(commit, "subject_period", "subject ends with a period", "drop the final period"))
    first = words[0]
    if first[0].isupper():
        out.append(Problem(commit, "subject_case", f"subject starts with {first!r}", "start with a lower-case verb"))
    elif first not in NOT_TENSE and re.search(r"(ed|ing|s)$", first):
        fix = "start with a command: add, fix"
        out.append(Problem(commit, "not_imperative", f"subject starts with {first!r}", fix))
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
        ["git", "-C", str(root), "log", f"--format={fmt}", rev_range],  # noqa: S607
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
