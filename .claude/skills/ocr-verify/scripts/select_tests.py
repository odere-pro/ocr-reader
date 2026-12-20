from __future__ import annotations

import argparse
import ast
import sys
from collections.abc import Iterable
from pathlib import Path

from devkit_lints.changed_files import BaseError, changed_files

ROOT = Path(__file__).resolve().parents[4]
TEST_ROOTS = ("tests", "src", ".claude/skills", "eval")
SKIP_PARTS = {".venv", "__pycache__", "worktrees", "node_modules"}


def is_test(path: str) -> bool:
    name = Path(path).name
    return name.endswith(".py") and (name.startswith("test_") or name.endswith("_test.py"))


def imported(file: Path) -> set[str]:
    try:
        tree = ast.parse(file.read_text(encoding="utf-8"))
    except (OSError, SyntaxError, ValueError):
        return set()
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            found.add(node.module)
            found.update(f"{node.module}.{a.name}" for a in node.names)
    return found


def test_files(root: Path) -> list[Path]:
    found = (p for top in TEST_ROOTS if (root / top).is_dir() for p in (root / top).rglob("*.py"))
    return sorted(p for p in found if is_test(p.name) and not SKIP_PARTS & set(p.relative_to(root).parts))


def module_of(path: str) -> str | None:
    parts = Path(path).with_suffix("").parts
    if parts[0] != "src" or len(parts) < 2:
        return None
    return ".".join(p for p in parts[1:] if p != "__init__")


def feature_tests(root: Path, path: str) -> list[str]:
    for folder in Path(path).parents:
        if folder == Path("src") or folder == Path("."):
            return []
        if (root / folder / "tests").is_dir():
            return [(folder / "tests").as_posix()]
    return []


def collapse(paths: Iterable[str]) -> list[str]:
    unique = sorted(set(paths))
    return [p for p in unique if not any(p != d and p.startswith(f"{d}/") for d in unique)]


def select(root: Path, changed: Iterable[str]) -> list[str]:
    picked: list[str] = []
    modules: set[str] = set()
    for path in changed:
        if not path.endswith(".py"):
            continue
        if is_test(path):
            picked += [path] if (root / path).is_file() else []
        elif module := module_of(path):
            modules.add(module)
            picked += feature_tests(root, path)
        elif (root / path).is_file():
            picked += [p.relative_to(root).as_posix() for p in (root / path).parent.glob("*.py") if is_test(p.name)]
    if modules:
        picked += [p.relative_to(root).as_posix() for p in test_files(root) if imported(p) & modules]
    return collapse(picked)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Print the tests that the change since BASE reaches.")
    parser.add_argument("--base", default="main")
    parser.add_argument("--kind", choices=("tests", "python"), default="tests")
    parser.add_argument("--root", type=Path, default=ROOT)
    args = parser.parse_args(argv)
    try:
        changed = [c.path for c in changed_files(args.root, args.base)]
    except BaseError as exc:
        print(f"select-tests: {exc}", file=sys.stderr)
        return 2
    if args.kind == "python":
        found = [p for p in changed if p.endswith(".py") and (args.root / p).is_file()]
    else:
        found = select(args.root, changed)
    print("\n".join(found))
    return 0


if __name__ == "__main__":
    sys.exit(main())
