import ast
import io
import re
import subprocess
import tokenize
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
MAX_FREE_TEXT = 0
DIRECTIVE = re.compile(
    r"#\s*(type:\s*ignore|noqa|pragma|pyright:|ruff:|fmt:|lint-tests:|pii-scan:|isort:|-\*-|coding[:=])"
)
HASH_COMMENT_FILES = (
    "Dockerfile",
    "Makefile",
    "compose.yaml",
    "compose.worker.yaml",
    "devkit.toml",
    "pyproject.toml",
    "ocr-reader.toml.example",
    "src/adapters/banks/registry.toml",
    "docs/compliance/models.yaml",
    "docs/compliance/regulation-profile.yaml",
    "docs/compliance/regulations.yaml",
    "docker/run-worker.sh",
    ".gitignore",
    ".dockerignore",
)
SLASH_COMMENT_FILES = ("docker/inspector/supervisor.mjs",)
HASH_COMMENT = re.compile(r"""^\s*#|\s#\s(?=(?:[^"']*["'][^"']*["'])*[^"']*$)""")


def _python_files() -> list[Path]:
    listed = subprocess.run(
        ["git", "ls-files", "*.py"],  # noqa: S607
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.split()
    return [ROOT / name for name in listed if (ROOT / name).is_file()]


def free_strings(source: str) -> list[int]:
    found = []
    for node in ast.walk(ast.parse(source)):
        for field in ("body", "orelse", "finalbody"):
            block = getattr(node, field, None)
            for stmt in block if isinstance(block, list) else []:
                if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant):
                    found += [stmt.lineno] if isinstance(stmt.value.value, str) else []
    return found


def free_comments(source: str) -> list[int]:
    found = []
    for token in tokenize.generate_tokens(io.StringIO(source).readline):
        if token.type != tokenize.COMMENT or (token.start[0] == 1 and token.string.startswith("#!")):
            continue
        directive = DIRECTIVE.match(token.string)
        if not directive or re.search(r"\s#\s", token.string[1:]):
            found.append(token.start[0])
    return found


def _python_free_text() -> list[str]:
    found = []
    for path in _python_files():
        source = path.read_text(encoding="utf-8")
        lines = sorted(set(free_strings(source) + free_comments(source)))
        found += [f"{path.relative_to(ROOT)}:{line}" for line in lines]
    return found


def _config_comments() -> list[str]:
    found = [
        f"{name}:{no}"
        for name in HASH_COMMENT_FILES
        for no, line in enumerate((ROOT / name).read_text(encoding="utf-8").splitlines(), 1)
        if HASH_COMMENT.search(line) and not (no == 1 and line.startswith("#!"))
    ]
    return found + [
        f"{name}:{no}"
        for name in SLASH_COMMENT_FILES
        for no, line in enumerate((ROOT / name).read_text(encoding="utf-8").splitlines(), 1)
        if line.lstrip().startswith(("//", "/*")) or re.search(r";\s*//", line)
    ]


@pytest.mark.req("REQ-28")
def test_code_and_config_have_no_free_text() -> None:
    found = _python_free_text() + _config_comments()
    assert len(found) <= MAX_FREE_TEXT, found[:20]


@pytest.mark.req("REQ-28")
@pytest.mark.parametrize(
    ("source", "strings", "comments"),
    [
        ('def f():\n    """Doc."""\n    return 1\n', [2], []),
        ("class A:\n    x: int\n    'attribute doc'\n", [3], []),
        ("x = 1  # why\n", [], [1]),
        ("x = f()  # noqa: S603  # fixed argv\n", [], [1]),
        ("x = f()  # type: ignore[arg-type]\n", [], []),
        ("#!/usr/bin/env python3\nx = '# not a comment'\n", [], []),
    ],
)
def test_the_scan_finds_each_kind_of_free_text(source: str, strings: list[int], comments: list[int]) -> None:
    assert (free_strings(source), free_comments(source)) == (strings, comments)
