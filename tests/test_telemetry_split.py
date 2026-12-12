"""Telemetry/sqlite.py is split (line caps) and every old name still imports from it."""

import ast
from pathlib import Path

import pytest

import adapters.telemetry as telemetry
from adapters.telemetry import sqlite

PKG = Path(telemetry.__file__).parent
CAP = 350
NAMES = ("SCHEMA", "RUN_COLUMNS", "_connect", "_first", "open_read_only", "SqliteRunStore", "AsyncRunStore",
         "_STOP", "_log", "percentile", "summary")  # fmt: skip


@pytest.mark.req("REQ-28")
def test_telemetry_modules_stay_under_line_cap():
    for path in PKG.glob("*.py"):
        lines = len(path.read_text().splitlines())
        assert lines <= CAP, f"{path.name} has {lines} lines"


@pytest.mark.req("REQ-28")
def test_old_names_still_import_from_sqlite():
    for name in NAMES:
        assert hasattr(sqlite, name), name
    from adapters.telemetry import async_store, queries, schema

    assert sqlite.AsyncRunStore is async_store.AsyncRunStore
    assert sqlite.summary is queries.summary
    assert sqlite._connect is schema.connect
    assert sqlite.SCHEMA is schema.SCHEMA


def _complexity(fn: ast.AST) -> int:
    branches = (ast.If, ast.For, ast.While, ast.Try, ast.With, ast.ExceptHandler, ast.BoolOp, ast.IfExp,
                ast.comprehension, ast.Match)  # fmt: skip
    return 1 + sum(isinstance(n, branches) for n in ast.walk(fn))


@pytest.mark.req("REQ-28")
def test_telemetry_functions_stay_simple():
    for path in PKG.glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.FunctionDef):
                assert _complexity(node) <= 10, f"{path.name}:{node.name}"
