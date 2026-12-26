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
    r"#\s*(?:type:\s*ignore(?:\[[\w, -]+\])?|noqa(?::\s*[A-Z]+\d+(?:,\s*[A-Z]+\d+)*)?|pragma:\s*no cover"
    r"|pyright:\s*[\w=, ]+|ruff:\s*noqa(?::\s*[A-Z\d, ]+)?|fmt:\s*(?:skip|off|on)|isort:\s*skip(?:_file)?"
    r"|pii-scan:\s*\S+|lint-tests:\s*ok\s.+|-\*-.*-\*-|coding[:=]\s*[\w-]+)\s*$"
)
HASH_SUFFIXES = (".toml", ".yaml", ".yml", ".sh", ".example", ".cfg", ".ini")
HASH_NAMES = ("Dockerfile", "Makefile", ".gitignore", ".dockerignore")
SLASH_SUFFIXES = (".js", ".mjs", ".ts", ".css")
VENDORED = ("src/adapters/api/swagger/", "src/adapters/dashboard/static/")
HASH_COMMENT = re.compile(r"""^\s*#|\s#\s(?=(?:[^"']*["'][^"']*["'])*[^"']*$)""")


def _tracked(pattern: str = ".") -> list[str]:
    listed = subprocess.run(  # noqa: S603
        ["git", "ls-files", pattern],  # noqa: S607
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.split()
    return [name for name in listed if (ROOT / name).is_file() and not name.startswith(VENDORED)]


def hash_comment_files(names: list[str]) -> list[str]:
    return [n for n in names if n.endswith(HASH_SUFFIXES) or Path(n).name in HASH_NAMES]


def slash_comment_files(names: list[str]) -> list[str]:
    return [n for n in names if n.endswith(SLASH_SUFFIXES)]


def _python_files() -> list[Path]:
    return [ROOT / name for name in _tracked("*.py")]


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
        parts = re.split(r"\s+(?=#)", token.string.strip())
        if not all(DIRECTIVE.fullmatch(part) for part in parts):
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
    names = _tracked()
    found = [
        f"{name}:{no}"
        for name in hash_comment_files(names)
        for no, line in enumerate((ROOT / name).read_text(encoding="utf-8").splitlines(), 1)
        if HASH_COMMENT.search(line) and not (no == 1 and line.startswith("#!"))
    ]
    return found + [
        f"{name}:{no}"
        for name in slash_comment_files(names)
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
        ("x = f()  # noqa: S603 - fixed argv\n", [], [1]),
        ("x = f()  # noqa: S603  (fixed argv)\n", [], [1]),
        ("if x:  # pragma: no cover - never\n    pass\n", [], [1]),
        ("x = f()  # noqa: E501  # type: ignore[misc]\n", [], []),
        ("time.sleep(1)  # lint-tests: ok polls a real container\n", [], []),
        ("#!/usr/bin/env python3\nx = '# not a comment'\n", [], []),
    ],
)
def test_the_scan_finds_each_kind_of_free_text(source: str, strings: list[int], comments: list[int]) -> None:
    assert (free_strings(source), free_comments(source)) == (strings, comments)


@pytest.mark.req("REQ-28")
def test_the_scan_reads_every_config_and_script_type() -> None:
    names = [
        "a/b.toml",
        "c.yaml",
        "run.sh",
        "x.toml.example",
        "Dockerfile",
        "d/Makefile",
        ".gitignore",
        "s.mjs",
        "e.py",
    ]
    assert hash_comment_files(names) == names[:7]
    assert slash_comment_files(names) == ["s.mjs"]
