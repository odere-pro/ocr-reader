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
DOMAIN_GROUPS = ("kernel", "tables", "statement", "checks")
NO_IO_CALLS = {"open", "print", "input"}
INTERFACES = ("cli", "api", "mcp", "worker")


def _production(folder: Path) -> list[Path]:
    return [f for f in folder.rglob("*.py") if "tests" not in f.relative_to(folder).parts]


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
        for f in _production(PKG / layer):
            bad += [f"{f.relative_to(PKG)} imports {m}" for m in imports(f) if m.startswith(forbidden)]
    assert bad == []


@pytest.mark.req("REQ-28")
def test_domain_does_no_io():
    bad = []
    for f in _production(PKG / "domain"):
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
    bad = []
    for own in INTERFACES:
        for f in _production(PKG / "adapters" / own):
            bad += _cross_interface(f, own, only_top_level=True)
    assert bad == []


@pytest.mark.req("REQ-28")
def test_only_cli_may_import_other_interfaces_and_only_lazily():
    bad = []
    for own in ("api", "mcp", "worker"):
        for f in _production(PKG / "adapters" / own):
            bad += _cross_interface(f, own, only_top_level=False)
    assert bad == []


def _feature_of(module: str) -> str | None:
    parts = module.split(".")
    if parts[0] not in FORBIDDEN or len(parts) < 2 or not (PKG / parts[0] / parts[1]).is_dir():
        return None
    if parts[1] in DOMAIN_GROUPS and len(parts) > 2:
        return ".".join(parts[:3])
    if parts[1] == "pipeline" and len(parts) > 3 and (PKG / "application" / "pipeline" / parts[2]).is_dir():
        return ".".join(parts[:3])
    return ".".join(parts[:2])


def _top_level_modules(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return [node.module for node in tree.body if isinstance(node, ast.ImportFrom) and node.module]


def core_feature_graph() -> dict[str, set[str]]:
    graph: dict[str, set[str]] = {}
    for layer in FORBIDDEN:
        for f in _production(PKG / layer):
            own = _feature_of(".".join(f.relative_to(PKG).with_suffix("").parts))
            if own is None:
                continue
            found = {feature for m in _top_level_modules(f) if (feature := _feature_of(m)) not in (None, own)}
            graph.setdefault(own, set()).update(found)
    return graph


def cycle_in(graph: dict[str, set[str]]) -> list[str]:
    done: set[str] = set()

    def visit(node: str, path: list[str]) -> list[str]:
        if node in path:
            return [*path[path.index(node) :], node]
        if node in done:
            return []
        for nxt in sorted(graph.get(node, ())):
            if found := visit(nxt, [*path, node]):
                return found
        done.add(node)
        return []

    return next((c for node in sorted(graph) if (c := visit(node, []))), [])


@pytest.mark.req("REQ-28")
def test_core_features_have_no_import_cycle():
    graph = core_feature_graph()
    assert len(graph) >= 19
    assert cycle_in(graph) == []


@pytest.mark.req("REQ-28")
def test_cycle_finder_sees_a_cycle():
    assert cycle_in({"domain.a": {"domain.b"}, "domain.b": {"domain.a"}}) == ["domain.a", "domain.b", "domain.a"]
    assert cycle_in({"domain.a": {"domain.b"}, "domain.b": set()}) == []
