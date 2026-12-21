from __future__ import annotations

import ast
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
SCANNED = ("src", "tests", "eval", "docker")
DOMAIN_GROUPS = ("kernel", "tables", "statement", "checks")


def public_names(package: str) -> set[str]:
    init = SRC.joinpath(*package.split("."), "__init__.py")
    for node in ast.parse(init.read_text(encoding="utf-8")).body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", "") == "__all__" for t in node.targets):
            return {ast.literal_eval(e) for e in getattr(node.value, "elts", [])}
    return set()


def is_test(path: Path) -> bool:
    return "tests" in path.relative_to(ROOT).parts


def feature_of(module: str) -> str | None:
    parts = module.split(".")
    if len(parts) < 3 or parts[0] != "domain" or parts[1] not in DOMAIN_GROUPS:
        return None
    return ".".join(parts[:3])


def inside(path: Path, feature: str) -> bool:
    return path.is_relative_to(SRC.joinpath(*feature.split(".")))


def is_submodule(feature: str, name: str) -> bool:
    return SRC.joinpath(*feature.split("."), f"{name}.py").is_file()


def name_problems(path: Path, feature: str, names: list[str]) -> list[str]:
    allowed = public_names(feature)
    return [
        f"{feature} does not list {name} in __all__"
        for name in names
        if name not in allowed and not (is_test(path) and is_submodule(feature, name))
    ]


def import_problems(path: Path, node: ast.ImportFrom) -> list[str]:
    module = node.module or ""
    feature = feature_of(module)
    if node.level or feature is None or inside(path, feature):
        return []
    if module != feature:
        helper = is_test(path) and ".tests." in f"{module}."
        return [] if helper else [f"imports the inner module {module}"]
    return name_problems(path, feature, [a.name for a in node.names])


def problems_in(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    where = path.relative_to(ROOT).as_posix()
    return [
        f"{where}:{node.lineno} {text}"
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom)
        for text in import_problems(path, node)
    ]


def python_files() -> list[Path]:
    return sorted(f for base in SCANNED for f in (ROOT / base).rglob("*.py"))


@pytest.mark.req("REQ-28")
def test_code_outside_a_domain_feature_imports_only_its_public_names() -> None:
    assert [p for f in python_files() for p in problems_in(f)] == []


@pytest.mark.req("REQ-28")
def test_the_public_name_gate_finds_an_inner_import_and_a_hidden_name() -> None:
    probe = SRC / "application" / "probe.py"
    inner = ast.parse("from domain.kernel.values.ibans import iban_valid").body[0]
    hidden = ast.parse("from domain.kernel.values import _no_such_name").body[0]
    assert isinstance(inner, ast.ImportFrom)
    assert isinstance(hidden, ast.ImportFrom)
    assert import_problems(probe, inner) == ["imports the inner module domain.kernel.values.ibans"]
    assert import_problems(probe, hidden) == ["domain.kernel.values does not list _no_such_name in __all__"]
