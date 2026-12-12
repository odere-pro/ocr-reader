"""meta.py: subcommands print Markdown tables; read_only_query refuses writes."""

from __future__ import annotations

import importlib.util
import sqlite3
from pathlib import Path

import pytest

from adapters.banks.toml_registry import TomlBankRegistry
from adapters.readers import FileReader
from adapters.recipes import MemoryRecipeStore
from adapters.store.memory import MemoryArtifactStore
from adapters.telemetry.queries import read_only_query
from adapters.telemetry.sqlite import SqliteRunStore, open_read_only
from application.pipeline import ParseStatementService
from application.ports import ParseRequest
from tests.corpus_files import corpus_file

SCRIPT = Path(__file__).resolve().parent / "meta.py"
spec = importlib.util.spec_from_file_location("meta_script", SCRIPT)
assert spec is not None
assert spec.loader is not None
meta = importlib.util.module_from_spec(spec)
spec.loader.exec_module(meta)


@pytest.fixture
def db(tmp_path):
    path = tmp_path / "runs.db"
    runs = SqliteRunStore(path)
    svc = ParseStatementService(reader=FileReader(), store=MemoryArtifactStore(), banks=TomlBankRegistry(),
                                recipes=MemoryRecipeStore(), events=runs, recorder=runs)  # fmt: skip
    name, data = corpus_file("hb_export.csv")
    svc.parse(ParseRequest(data=data, filename=name))
    svc.parse(ParseRequest(data=b"", filename="empty.csv"))
    runs.close()
    return path


@pytest.mark.req("REQ-31")
@pytest.mark.parametrize("cmd", ["runs", "errors", "banks", "models"])
def test_subcommands_print_a_table(db, capsys, cmd):
    assert meta.main(["--db", str(db), cmd]) == 0
    out = capsys.readouterr().out
    assert "|---|" in out


@pytest.mark.req("REQ-31")
def test_runs_lists_the_parsed_files(db, capsys):
    assert meta.main(["--db", str(db), "runs", "-n", "5"]) == 0
    out = capsys.readouterr().out
    assert "hb_export.csv" in out
    assert "empty.csv" in out


@pytest.mark.req("REQ-31")
def test_sql_runs_a_select_and_rejects_a_write(db, capsys):
    assert meta.main(["--db", str(db), "sql", "SELECT COUNT(*) AS n FROM runs"]) == 0
    assert "| 2 |" in capsys.readouterr().out
    assert meta.main(["--db", str(db), "sql", "DELETE FROM runs"]) == 1


@pytest.mark.req("REQ-31")
def test_missing_database_is_a_clear_message(tmp_path):
    with pytest.raises(SystemExit) as exc:
        meta.main(["--db", str(tmp_path / "none.db"), "runs"])
    assert "No database" in str(exc.value)


@pytest.mark.req("REQ-31")
def test_limits_lists_and_filters(capsys):
    assert meta.main(["limits"]) == 0
    out = capsys.readouterr().out
    assert "docs/limits.md:" in out
    assert "Module lines" in out
    assert meta.main(["limits", "loopback"]) == 0
    out = capsys.readouterr().out
    assert "Host" in out
    assert "Module lines" not in out
    assert meta.main(["limits", "no such topic"]) == 0
    assert "No row matches" in capsys.readouterr().out


@pytest.mark.req("REQ-31")
def test_cassettes_table(capsys):
    assert meta.main(["cassettes"]) == 0
    out = capsys.readouterr().out
    assert "| file | cassette | golden | golden status |" in out
    assert "present" in out


@pytest.mark.req("REQ-31")
def test_read_only_query_rejects_non_select(db):
    conn = open_read_only(db)
    with pytest.raises(ValueError, match="Only SELECT"):
        read_only_query(conn, "DROP TABLE runs")
    cols, rows = read_only_query(conn, "SELECT 1 AS x")
    assert cols == ["x"]
    assert rows == [(1,)]
    with pytest.raises(sqlite3.Error):
        read_only_query(conn, "SELECT * FROM missing_table")
