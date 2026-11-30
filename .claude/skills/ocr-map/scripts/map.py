"""Navigate ocr-reader: modules by layer with their purpose line, and a symbol finder.

Usage:
  uv run python .claude/skills/ocr-map/scripts/map.py [tree] [--layer PREFIX]
  uv run python .claude/skills/ocr-map/scripts/map.py symbols TERM [--tests]

``tree`` prints ``path lines purpose`` per module, grouped by package. ``symbols`` prints ``path:line kind name``
for every top-level class or function (and method) whose name contains TERM. Read-only, stdlib only.
"""

from __future__ import annotations

import argparse
import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
SRC = ROOT / "src"
TESTS = ROOT / "tests"


def purpose(tree: ast.Module) -> str:
    doc = ast.get_docstring(tree) or ""
    return doc.strip().splitlines()[0] if doc.strip() else "-"


def modules(base: Path, layer: str | None) -> list[Path]:
    paths = sorted(p for p in base.rglob("*.py") if "__pycache__" not in p.parts)
    if layer:
        prefix = layer.strip("/")
        paths = [p for p in paths if p.relative_to(base).as_posix().startswith(prefix)]
    return paths


def tree_lines(layer: str | None) -> list[str]:
    out: list[str] = []
    package = None
    for path in modules(SRC, layer):
        rel = path.relative_to(SRC)
        pkg = rel.parent.as_posix() if rel.parent.as_posix() != "." else "(root)"
        if pkg != package:
            package = pkg
            out.append(f"\n## {pkg}")
        text = path.read_text(encoding="utf-8")
        if not text.strip():
            continue
        out.append(f"{rel.name:<28} {len(text.splitlines()):>4}  {purpose(ast.parse(text))}")
    return out


def symbol_nodes(tree: ast.Module) -> list[tuple[ast.AST, str]]:
    found: list[tuple[ast.AST, str]] = []
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            found.append((node, "class"))
            found += [(m, "method") for m in node.body if isinstance(m, ast.FunctionDef | ast.AsyncFunctionDef)]
        elif isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            found.append((node, "def"))
    return found


def symbol_lines(term: str, with_tests: bool) -> list[str]:
    needle = term.lower()
    bases = [SRC, TESTS] if with_tests else [SRC]
    out: list[str] = []
    for base in bases:
        for path in modules(base, None):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node, kind in symbol_nodes(tree):
                name = getattr(node, "name", "")
                if needle in name.lower():
                    out.append(f"{path.relative_to(ROOT)}:{getattr(node, 'lineno', 0)} {kind} {name}")
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Navigate ocr-reader modules and symbols.")
    sub = parser.add_subparsers(dest="cmd")
    tree = sub.add_parser("tree", help="modules by package with line count and purpose")
    tree.add_argument("--layer", help="path prefix under src, e.g. adapters/readers")
    sym = sub.add_parser("symbols", help="find classes and functions by name")
    sym.add_argument("term")
    sym.add_argument("--tests", action="store_true", help="also search tests/")
    parser.add_argument("--layer", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.cmd == "symbols":
        lines = symbol_lines(args.term, args.tests)
        print("\n".join(lines) if lines else f"No symbol matches {args.term!r}.")
        return 0 if lines else 1
    print("\n".join(tree_lines(args.layer)).lstrip("\n"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
