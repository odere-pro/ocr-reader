from __future__ import annotations

import ast
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[1] / "src"
CORE = ("domain", "application")
TIME_MODULES = {"time", "datetime", "date"}
TIME_CALLS = {"monotonic", "time", "perf_counter", "sleep", "now", "utcnow", "today"}
ENV_NAMES = {"environ", "getenv"}
ENV_READERS = (
    "security.py",
    "adapters/api/app.py",
    "adapters/cli/app.py",
    "adapters/cli/serve.py",
    "adapters/cli/share.py",
    "adapters/container/health.py",
    "adapters/container/run.py",
    "adapters/mcp/server.py",
    "adapters/sidecar/run.py",
    "adapters/worker/serve.py",
)


def _production(root: Path) -> list[Path]:
    return sorted(f for f in root.rglob("*.py") if "tests" not in f.relative_to(SRC).parts)


def _owner(node: ast.Attribute) -> str:
    if isinstance(node.value, ast.Name):
        return node.value.id
    return node.value.attr if isinstance(node.value, ast.Attribute) else ""


def direct_time(tree: ast.AST) -> list[str]:
    found: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and node.attr in TIME_CALLS and _owner(node) in TIME_MODULES:
            found.append(f"{_owner(node)}.{node.attr}")
        if isinstance(node, ast.ImportFrom) and node.module == "time":
            found += [f"from time import {a.name}" for a in node.names if a.name in TIME_CALLS]
    return found


def env_reads(tree: ast.AST) -> list[str]:
    found: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and node.attr in ENV_NAMES and _owner(node) == "os":
            found.append(f"os.{node.attr}")
        if isinstance(node, ast.ImportFrom) and node.module == "os":
            found += [f"from os import {a.name}" for a in node.names if a.name in ENV_NAMES]
    return found


def _scan(files: list[Path], find) -> dict[str, list[str]]:
    hits = {str(f.relative_to(SRC)): find(ast.parse(f.read_text(encoding="utf-8"))) for f in files}
    return {name: calls for name, calls in hits.items() if calls}


@pytest.mark.req("REQ-28")
def test_the_core_gets_time_only_from_the_clock_port():
    assert _scan([f for layer in CORE for f in _production(SRC / layer)], direct_time) == {}


@pytest.mark.req("REQ-28")
def test_the_time_gate_finds_each_form_of_a_direct_call():
    text = "import time\nfrom time import sleep\nfrom datetime import date, datetime\nimport datetime as d\n"
    text += "a = time.monotonic()\nb = datetime.now()\nc = date.today()\ne = d.datetime.now()\nf = time.time()\n"
    assert sorted(direct_time(ast.parse(text))) == [
        "date.today",
        "datetime.now",
        "datetime.now",
        "from time import sleep",
        "time.monotonic",
        "time.time",
    ]


@pytest.mark.req("REQ-28")
def test_only_the_entry_points_and_the_composition_root_read_the_environment():
    readers = _scan(_production(SRC), env_reads)
    assert sorted(readers) == sorted(ENV_READERS)


@pytest.mark.req("REQ-28")
def test_the_environment_gate_finds_each_form():
    text = "import os\na = os.environ\nb = os.getenv('X')\nfrom os import environ, getenv, sep\n"
    assert sorted(env_reads(ast.parse(text))) == [
        "from os import environ",
        "from os import getenv",
        "os.environ",
        "os.getenv",
    ]
