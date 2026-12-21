from __future__ import annotations

import ast
import importlib
import inspect
import re
from pathlib import Path
from typing import Protocol

import pytest

from domain.kernel.errors import Code

pytestmark = pytest.mark.req("REQ-28")

OPS = Path(__file__).resolve().parents[1] / "src" / "ops"
MODULES = ("frames", "secure", "gateway", "observe")
ADAPTERS = OPS.parent / "adapters"
ONE_TRY_ADAPTERS = ("sidecar", "sidecar_client", "models")
APP_PACKAGES = frozenset({"domain", "application", "adapters", "wiring", "security", "ocr_reader"})
OWN_PARTS = ("config.py", "codes.py", "ports.py", "fakes.py", "AGENTS.md", "TODO.md")
MAX_PORT_METHODS = 2
RETRY_WORDS = re.compile(r"retry|retries|backoff|sleep", re.I)
READ_CALLS = frozenset({"open", "read_text", "read_bytes", "getenv", "environ", "load_dotenv"})


def _production(module: str) -> list[Path]:
    return sorted(p for p in (OPS / module).rglob("*.py") if "tests" not in p.relative_to(OPS).parts)


def _imported(tree: ast.AST) -> list[str]:
    found: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found += [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module:
            found.append(node.module)
    return found


def import_problems(module: str, tree: ast.AST) -> list[str]:
    bad = []
    for name in _imported(tree):
        parts = name.split(".")
        if parts[0] in APP_PACKAGES or (parts[0] == "ops" and (len(parts) < 2 or parts[1] != module)):
            bad.append(name)
    return bad


def _names(tree: ast.AST) -> list[str]:
    found: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            found.append(node.id)
        elif isinstance(node, ast.Attribute):
            found.append(node.attr)
        elif isinstance(node, ast.FunctionDef | ast.ClassDef):
            found.append(node.name)
        elif isinstance(node, ast.arg):
            found.append(node.arg)
    return found


def retry_problems(tree: ast.AST) -> list[str]:
    return [name for name in _names(tree) if RETRY_WORDS.search(name)]


def read_problems(tree: ast.AST) -> list[str]:
    return [name for name in _names(tree) if name in READ_CALLS]


def _trees(module: str) -> dict[str, ast.AST]:
    return {str(p.relative_to(OPS)): ast.parse(p.read_text(encoding="utf-8")) for p in _production(module)}


@pytest.mark.parametrize("module", MODULES)
def test_an_ops_module_imports_no_app_package_and_no_other_ops_module(module: str) -> None:
    found = {path: bad for path, tree in _trees(module).items() if (bad := import_problems(module, tree))}
    assert found == {}


@pytest.mark.parametrize("module", MODULES)
def test_an_ops_module_has_no_retry_backoff_or_sleep(module: str) -> None:
    found = {path: bad for path, tree in _trees(module).items() if (bad := retry_problems(tree))}
    assert found == {}


@pytest.mark.parametrize("feature", ONE_TRY_ADAPTERS)
def test_a_model_or_sidecar_adapter_has_no_retry_backoff_or_sleep(feature: str) -> None:
    folder = ADAPTERS / feature
    paths = [p for p in folder.rglob("*.py") if "tests" not in p.relative_to(folder).parts]
    trees = {str(p.relative_to(ADAPTERS)): ast.parse(p.read_text(encoding="utf-8")) for p in paths}
    assert trees
    assert {path: bad for path, tree in trees.items() if (bad := retry_problems(tree))} == {}


@pytest.mark.parametrize("module", MODULES)
def test_an_ops_module_reads_no_environment_and_no_file(module: str) -> None:
    found = {path: bad for path, tree in _trees(module).items() if (bad := read_problems(tree))}
    assert found == {}


@pytest.mark.parametrize("module", MODULES)
def test_an_ops_module_owns_its_parts(module: str) -> None:
    assert [part for part in OWN_PARTS if not (OPS / module / part).is_file()] == []


@pytest.mark.parametrize("module", MODULES)
def test_each_ops_code_is_an_app_code(module: str) -> None:
    codes = importlib.import_module(f"ops.{module}.codes")
    assert codes.CODES
    assert sorted(set(codes.CODES) - {code.value for code in Code}) == []


def _ports(module: str) -> list[type]:
    ports = importlib.import_module(f"ops.{module}.ports")
    found = [value for value in vars(ports).values() if inspect.isclass(value) and value.__module__ == ports.__name__]
    return [value for value in found if Protocol in getattr(value, "__mro__", ()) or _is_protocol(value)]


def _is_protocol(value: type) -> bool:
    return bool(getattr(value, "_is_protocol", False))


@pytest.mark.parametrize("module", MODULES)
def test_each_port_is_narrow(module: str) -> None:
    ports = _ports(module)
    assert ports
    wide = {
        p.__name__: n for p in ports if (n := len([m for m in vars(p) if not m.startswith("_")])) > MAX_PORT_METHODS
    }
    assert wide == {}


@pytest.mark.parametrize(
    "host", ["127.0.0.1", "::1", "[::1]", "localhost", "::ffff:127.0.0.1", "10.0.0.1", "example.org", "", None]
)
def test_the_loopback_copies_agree(host: str | None) -> None:
    gateway = importlib.import_module("ops.gateway.hosts")
    secure = importlib.import_module("ops.secure.hosts")
    assert gateway.is_loopback_host(host) is secure.is_loopback_host(host)


@pytest.mark.parametrize(
    ("source", "finder"),
    [
        ("import domain.kernel.errors", lambda tree: import_problems("frames", tree)),
        ("from ops.secure import codes", lambda tree: import_problems("frames", tree)),
        ("import ops", lambda tree: import_problems("frames", tree)),
        ("def call_with_retry(): ...", retry_problems),
        ("for _ in range(3):\n    time.sleep(1)", retry_problems),
        ("BACKOFF_S = (0.5,)", retry_problems),
        ("os.environ.get('KEY')", read_problems),
        ("open('x')", read_problems),
        ("Path('x').read_text()", read_problems),
    ],
)
def test_each_rule_finds_a_planted_break(source: str, finder) -> None:
    assert finder(ast.parse(source)) != []
