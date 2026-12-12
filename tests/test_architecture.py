"""Hexagon rules: the core (domain, application) never depends on adapters or infrastructure."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

PKG = Path(__file__).resolve().parents[1] / "src"

INFRASTRUCTURE = (
    "httpx", "pypdfium2", "pdfplumber", "openpyxl", "sqlite3", "fastapi", "mcp", "uvicorn", "python_calamine",
)  # fmt: skip
FORBIDDEN = {
    "domain": ("application", "adapters", "wiring", *INFRASTRUCTURE),
    "application": ("adapters", "wiring", *INFRASTRUCTURE),
}
NO_IO_CALLS = {"open", "print", "input"}
INTERFACES = ("cli", "api", "mcp", "worker")
"""The driving adapters: each is independent of the others."""


def imports(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            out += [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module:
            out.append(node.module)
    return out


@pytest.mark.req("REQ-28")
def test_core_does_not_import_adapters():
    bad = []
    for layer, forbidden in FORBIDDEN.items():
        for f in (PKG / layer).rglob("*.py"):
            bad += [f"{f.relative_to(PKG)} imports {m}" for m in imports(f) if m.startswith(forbidden)]
    assert bad == []


@pytest.mark.req("REQ-28")
def test_domain_does_no_io():
    bad = []
    for f in (PKG / "domain").rglob("*.py"):
        for node in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in NO_IO_CALLS:
                bad.append(f"{f.name}:{node.lineno} calls {node.func.id}()")
            if isinstance(node, ast.Attribute) and node.attr in (
                "read_text",
                "write_text",
                "read_bytes",
                "write_bytes",
            ):
                bad.append(f"{f.name}:{node.lineno} uses .{node.attr}")
    assert bad == []


@pytest.mark.req("REQ-28")
def test_runtime_package_has_no_devtools():
    assert not (PKG / "devtools").exists(), "the wheel ships no benchmark or fixture tooling"
    assert not (PKG / "cli.py").exists(), "CLI lives in adapters/cli/"


def _function_import_lines(path: Path) -> set[int]:
    lines: set[int] = set()
    for fn in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(fn, ast.FunctionDef | ast.AsyncFunctionDef):
            lines |= {n.lineno for n in ast.walk(fn) if isinstance(n, ast.Import | ast.ImportFrom)}
    return lines


def _imported_modules(node: ast.Import | ast.ImportFrom, path: Path) -> list[str]:
    """Absolute dotted names an import statement can reach (relative imports resolved against the file)."""
    if isinstance(node, ast.Import):
        return [a.name for a in node.names]
    base = node.module or ""
    if node.level:
        parts = [*path.relative_to(PKG).parts[:-1]]
        parts = parts[: len(parts) - node.level + 1]
        base = ".".join([*parts, *([node.module] if node.module else [])])
    return [base, *(f"{base}.{a.name}" for a in node.names)]


def _cross_interface(path: Path, own: str, only_top_level: bool) -> list[str]:
    exempt = _function_import_lines(path) if only_top_level else set()
    bad = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if not isinstance(node, ast.Import | ast.ImportFrom) or node.lineno in exempt:
            continue
        for other in (i for i in INTERFACES if i != own):
            target = f"adapters.{other}"
            bad += [
                f"{path.relative_to(PKG)}:{node.lineno} imports {n}"
                for n in _imported_modules(node, path)
                if n == target or n.startswith(target + ".")
            ]
    return bad


@pytest.mark.req("REQ-28")
def test_interface_adapters_do_not_import_each_other():
    """cli, api, mcp and worker are independent: no import among them at module level.

    Imports inside function bodies are exempt here on purpose (serve-mcp lazily imports the MCP adapter so the
    mcp extra stays optional); the lazy-import test below pins exactly which ones are allowed.
    """
    bad = []
    for own in INTERFACES:
        for f in (PKG / "adapters" / own).rglob("*.py"):
            bad += _cross_interface(f, own, only_top_level=True)
    assert bad == []


@pytest.mark.req("REQ-28")
def test_only_cli_may_import_other_interfaces_and_only_lazily():
    """api, mcp and worker never import a sibling at all (lazy or not); cli may, inside function bodies only."""
    bad = []
    for own in ("api", "mcp", "worker"):
        for f in (PKG / "adapters" / own).rglob("*.py"):
            bad += _cross_interface(f, own, only_top_level=False)
    assert bad == []
