from __future__ import annotations

import ast
from pathlib import Path

import pytest

from application.ports.fakes import FAKES

pytestmark = pytest.mark.req("REQ-28")

ROOT = Path(__file__).resolve().parents[4]
CORE = (ROOT / "src" / "application", ROOT / "src" / "domain")
PORTS = ROOT / "src" / "application" / "ports"
PORT_MODULES = ("inbound.py", "outbound.py", "clock.py")
MAX_PORT_METHODS = 2


def _production(folder: Path) -> list[Path]:
    return sorted(p for p in folder.rglob("*.py") if "tests" not in p.relative_to(folder).parts)


def _protocols(path: Path) -> list[ast.ClassDef]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.ClassDef) and any(ast.unparse(base) == "Protocol" for base in node.bases)
    ]


def port_classes() -> dict[str, ast.ClassDef]:
    return {node.name: node for name in PORT_MODULES for node in _protocols(PORTS / name)}


def own_methods(node: ast.ClassDef) -> list[str]:
    return [item.name for item in node.body if isinstance(item, ast.FunctionDef)]


def members(name: str, ports: dict[str, ast.ClassDef]) -> set[str]:
    node = ports[name]
    found = set(own_methods(node))
    for base in node.bases:
        if (base_name := ast.unparse(base)) in ports:
            found |= members(base_name, ports)
    return found


def stray_protocols() -> list[str]:
    allowed = {PORTS / name for name in PORT_MODULES}
    return [
        f"{path.relative_to(ROOT)}::{node.name}"
        for folder in CORE
        for path in _production(folder)
        if path not in allowed
        for node in _protocols(path)
    ]


def contract_ports() -> set[str]:
    found: set[str] = set()
    for path in (ROOT / "src").rglob("test_contract_*.py"):
        for node in ast.parse(path.read_text(encoding="utf-8")).body:
            if isinstance(node, ast.Assign) and any(ast.unparse(t) == "CONTRACTS" for t in node.targets):
                found |= set(ast.literal_eval(node.value))
    return found


def test_each_core_protocol_lives_in_a_ports_module() -> None:
    assert stray_protocols() == []


def test_each_port_has_at_most_two_methods() -> None:
    wide = {name: own_methods(node) for name, node in port_classes().items()}
    assert {name: found for name, found in wide.items() if len(found) > MAX_PORT_METHODS} == {}


def test_each_port_has_a_fake_with_its_methods() -> None:
    ports = port_classes()
    missing = {name: sorted(members(name, ports) - set(dir(FAKES.get(name, object)))) for name in ports}
    assert {name: gap for name, gap in missing.items() if name not in FAKES or gap} == {}


def test_each_port_has_a_contract_test() -> None:
    assert sorted(set(port_classes()) - contract_ports()) == []
