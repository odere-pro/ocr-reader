"""Check that Markdown docs point at real things: links, code fences, shell commands, repo paths.

Usage: uv run python .claude/skills/ocr-docs/scripts/docs_check.py FILE...
Checks: D1 links, D2 balanced fences, D3 shell commands in fenced blocks, D4 repo paths in inline code.
"""

from __future__ import annotations

import argparse
import importlib.util
import re
import shlex
import subprocess
import sys
import tomllib
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
SHELL_TAGS = {"", "bash", "sh", "shell", "console"}
PATH_PREFIXES = ("src/", "tests/", "docs/", "samples/", ".claude/")
PATH_NAMES = {"Makefile", "pyproject.toml", "README.md", "AGENTS.md", "ocr-reader.toml.example"}
FLAGS_WITH_VALUE = {"--extra", "--with", "--python", "-p", "--group", "--project"}

FENCE_OPEN_RE = re.compile(r"^\s*(`{3,}|~{3,})\s*([^`\s]*)")
LINK_RE = re.compile(r"\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
CODE_SPAN_RE = re.compile(r"`([^`\n]+)`")
GIT_SPAN_RE = re.compile(r"^git show ([0-9a-fA-F]{4,40}):(\S+)$")
PATH_SPAN_RE = re.compile(r"^[\w./*\-]+$")
SCHEME_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.\-]*:")
SEGMENT_SPLIT_RE = re.compile(r"&&|\|\||;|\|")
TARGET_RE = re.compile(r"^([^\s#.=:\t][^:=#]*?)\s*:(?!=)", re.MULTILINE)


@dataclass
class Doc:
    prose: list[tuple[int, str]] = field(default_factory=list)
    blocks: list[tuple[str, list[tuple[int, str]]]] = field(default_factory=list)
    unclosed: tuple[int, str] | None = None


def split_doc(lines: list[str]) -> Doc:
    """Separate prose lines from fenced code blocks. Record a fence left open at the end."""
    doc = Doc()
    fence = ""
    start, tag, body = 0, "", []
    for no, raw in enumerate(lines, 1):
        if not fence:
            match = FENCE_OPEN_RE.match(raw)
            if match:
                fence, tag, start, body = match.group(1), match.group(2).lower(), no, []
            else:
                doc.prose.append((no, raw))
            continue
        stripped = raw.strip()
        if stripped and stripped == fence[0] * len(stripped) and len(stripped) >= len(fence):
            doc.blocks.append((tag, body))
            fence = ""
        else:
            body.append((no, raw))
    if fence:
        doc.unclosed = (start, fence)
        doc.blocks.append((tag, body))
    return doc


# ---------------------------------------------------------------- D1


def check_links(path: Path, doc: Doc) -> list[str]:
    out = []
    for no, raw in doc.prose:
        text = CODE_SPAN_RE.sub("", raw)
        for target in LINK_RE.findall(text):
            if target.startswith("#") or SCHEME_RE.match(target):
                continue
            file_part = target.split("#", 1)[0].split("?", 1)[0]
            if not file_part:
                continue
            base = ROOT if file_part.startswith("/") else path.parent
            if not (base / file_part.lstrip("/")).exists():
                out.append(f"{path}:{no}: D1 broken link '{target}'")
    return out


# ---------------------------------------------------------------- D2


def check_fences(path: Path, doc: Doc) -> list[str]:
    if doc.unclosed:
        return [f"{path}:{doc.unclosed[0]}: D2 code fence opened here is never closed"]
    return []


# ---------------------------------------------------------------- D3


@cache
def cli_commands() -> dict:
    import typer.main

    from adapters.cli.app import app

    return dict(typer.main.get_command(app).commands)


@cache
def make_targets() -> set[str]:
    makefile = ROOT / "Makefile"
    if not makefile.exists():
        return set()
    names: set[str] = set()
    for match in TARGET_RE.finditer(makefile.read_text(encoding="utf-8")):
        names.update(match.group(1).split())
    return names


@cache
def extras() -> set[str]:
    data = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    return set(data.get("project", {}).get("optional-dependencies", {}))


def looks_like_path(arg: str) -> bool:
    return "/" in arg or "." in arg or arg.startswith(("~", "<", "$", '"', "'"))


def check_ocr_reader(args: list[str]) -> list[str]:
    if not args or args[0].startswith("-"):
        return []
    try:
        commands = cli_commands()
    except ImportError as exc:
        return [f"cannot load the CLI app to check commands ({exc})"]
    first = args[0]
    if first not in commands:
        if looks_like_path(first):
            return []  # default command: parse <path>
        return [f"unknown command 'ocr-reader {first}'"]
    sub = getattr(commands[first], "commands", None)
    if sub and len(args) > 1 and not args[1].startswith("-") and args[1] not in sub:
        return [f"unknown sub-command 'ocr-reader {first} {args[1]}'"]
    return []


def check_python(args: list[str]) -> list[str]:
    if len(args) >= 2 and args[0] == "-m":
        try:
            found = importlib.util.find_spec(args[1]) is not None
        except (ImportError, ValueError):
            found = False
        return [] if found else [f"module '{args[1]}' not found"]
    target = next((a for a in args if a.endswith(".py")), None)
    if target and not (ROOT / target).exists():
        return [f"script '{target}' not found"]
    return []


def drop_flags(tokens: list[str]) -> list[str]:
    tokens = list(tokens)
    while tokens and tokens[0].startswith("-"):
        flag = tokens.pop(0)
        if flag in FLAGS_WITH_VALUE and tokens:
            tokens.pop(0)
    return tokens


def check_uv(args: list[str]) -> list[str]:
    if args[:1] == ["sync"]:
        problems = []
        for i, arg in enumerate(args):
            if arg == "--extra" and i + 1 < len(args) and args[i + 1] not in extras():
                problems.append(f"extra '{args[i + 1]}' is not in pyproject.toml")
        return problems
    if args[:1] != ["run"]:
        return []
    rest = drop_flags(args[1:])
    if not rest:
        return []
    head, tail = rest[0], rest[1:]
    if head == "ocr-reader":
        return check_ocr_reader(tail)
    if head == "python":
        return check_python(tail)
    if head == "mcp" and tail[:1] == ["dev"] and len(tail) > 1 and not (ROOT / tail[1]).exists():
        return [f"path '{tail[1]}' not found"]
    return []


def check_make(args: list[str]) -> list[str]:
    targets = make_targets()
    names = [a for a in args if not a.startswith("-") and "=" not in a]
    return [f"make target '{n}' not in Makefile" for n in names if n not in targets]


def check_segment(segment: str) -> list[str]:
    try:
        tokens = shlex.split(segment)
    except ValueError:
        tokens = segment.split()
    if not tokens:
        return []
    if tokens[0] == "uv":
        return check_uv(tokens[1:])
    if tokens[0] == "make":
        return check_make(tokens[1:])
    return []


def shell_lines(doc: Doc):
    for tag, body in doc.blocks:
        if tag not in SHELL_TAGS:
            continue
        for no, raw in body:
            text = raw.strip().removeprefix("$ ")
            text = re.sub(r"\s+#.*$", "", text)
            if text and not text.startswith("#"):
                yield no, text


def check_shell(path: Path, doc: Doc) -> list[str]:
    out = []
    for no, text in shell_lines(doc):
        for segment in SEGMENT_SPLIT_RE.split(text):
            out.extend(f"{path}:{no}: D3 {msg}" for msg in check_segment(segment.strip()))
    return out


# ---------------------------------------------------------------- D4


def git_has(sha: str, rel: str) -> bool:
    result = subprocess.run(  # noqa: S603
        ["git", "cat-file", "-e", f"{sha}:{rel}"],  # noqa: S607
        cwd=ROOT,
        capture_output=True,
        check=False,
    )
    return result.returncode == 0


def span_path(span: str) -> str | None:
    """Return the repo path inside an inline code span, or None when it is not one."""
    candidate = re.split(r"::|#", span, maxsplit=1)[0]
    candidate = re.sub(r":\d+(?:-\d+)?$", "", candidate)
    if not PATH_SPAN_RE.match(candidate) or "NNNN" in candidate:
        return None
    if candidate in PATH_NAMES or candidate.startswith(PATH_PREFIXES):
        return candidate
    return None


def path_exists(candidate: str) -> bool:
    if "*" in candidate:
        return any(ROOT.glob(candidate))
    return (ROOT / candidate).exists()


def check_span(path: Path, no: int, span: str) -> list[str]:
    span = span.strip()
    git = GIT_SPAN_RE.match(span)
    if git:
        if git_has(git.group(1), git.group(2)):
            return []
        return [f"{path}:{no}: D4 '{span}' does not exist in git"]
    candidate = span_path(span)
    if candidate and not path_exists(candidate):
        return [f"{path}:{no}: D4 path '{candidate}' does not exist"]
    return []


def check_paths(path: Path, doc: Doc) -> list[str]:
    out = []
    for no, raw in doc.prose:
        for span in CODE_SPAN_RE.findall(raw):
            out.extend(check_span(path, no, span))
    return out


# ---------------------------------------------------------------- driver


def check_file(path: Path) -> list[str]:
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        return [f"{path}:0: D1 cannot read file ({exc.__class__.__name__})"]
    doc = split_doc(lines)
    return [*check_links(path, doc), *check_fences(path, doc), *check_shell(path, doc), *check_paths(path, doc)]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check that docs point at real files, commands and paths.")
    parser.add_argument("files", nargs="+", type=Path)
    args = parser.parse_args(argv)
    sys.path.insert(0, str(ROOT))
    problems: list[str] = []
    for path in args.files:
        problems += check_file(path)
    for problem in problems:
        print(problem)
    print(f"{len(problems)} problems in {len(args.files)} files")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
