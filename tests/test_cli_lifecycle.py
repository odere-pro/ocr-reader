"""Every CLI command closes the service it builds, so the queued run row is in the DB before the process exits."""

from __future__ import annotations

import sqlite3
import time
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

import ocr_reader
from adapters.cli.app import app as cli_app
from adapters.telemetry.sqlite import SqliteRunStore
from domain.errors import ConfigurationError

from .test_cli import CSV


@pytest.fixture
def built(monkeypatch: pytest.MonkeyPatch) -> list[Any]:
    """Every service the CLI builds."""
    services: list[Any] = []
    real = ocr_reader.build_service

    def build(*args: Any, **kwargs: Any) -> Any:
        services.append(real(*args, **kwargs))
        return services[-1]

    monkeypatch.setattr(ocr_reader, "build_service", build)
    return services


def run(tmp_path: Path, *args: str) -> Any:
    """The rebuild command needs the raw config file."""
    cfg = tmp_path / "c.toml"
    cfg.write_text(f'recipes_dir = "{tmp_path / "recipes"}"\nkeep_files = "always"\n')
    return CliRunner().invoke(cli_app, [*args, "--out", str(tmp_path / "out"), "-c", str(cfg)])


def run_rows(out: Path) -> int:
    conn = sqlite3.connect(out / "ocr-reader.db")
    try:
        return conn.execute("SELECT count(*) FROM runs").fetchone()[0]
    finally:
        conn.close()


def slow_writes(monkeypatch: pytest.MonkeyPatch) -> None:
    real = SqliteRunStore.record_run

    def record_run(self: SqliteRunStore, meta: dict[str, Any]) -> None:
        time.sleep(0.3)  # lint-tests: ok a slow disk is the condition under test
        real(self, meta)

    monkeypatch.setattr(SqliteRunStore, "record_run", record_run)


@pytest.mark.req("REQ-16")
def test_run_row_is_stored_when_parse_exits(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    slow_writes(monkeypatch)
    f = tmp_path / "s.csv"
    f.write_text(CSV)
    run(tmp_path, "parse", str(f), "--no-agents", "--no-learn")
    assert run_rows(tmp_path / "out") == 1


@pytest.mark.req("REQ-16")
def test_run_row_is_stored_when_rebuild_exits(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    f = tmp_path / "s.csv"
    f.write_text(CSV)
    run(tmp_path, "parse", str(f), "--no-agents", "--no-learn")
    job = next((tmp_path / "out").glob("*/raw")).parent
    slow_writes(monkeypatch)
    cfg = tmp_path / "c.toml"
    result = CliRunner().invoke(cli_app, ["rebuild", str(job), "--out", str(tmp_path / "again"), "-c", str(cfg)])
    assert result.exit_code == 0, result.output
    assert run_rows(tmp_path / "again") == 1


@pytest.mark.req("REQ-16")
@pytest.mark.parametrize("command", ["parse", "inspect", "validate"])
@pytest.mark.parametrize("text", [CSV, ""], ids=["good", "empty"])
def test_command_closes_the_service_on_success_and_failure(tmp_path: Path, built: list[Any], command: str, text: str):
    f = tmp_path / "s.csv"
    f.write_text(text)
    run(tmp_path, command, str(f), *(["--no-agents"] if command == "parse" else []))
    assert len(built) == 1
    with pytest.raises(ConfigurationError, match="closed"):
        built[0].inspect(CSV.encode(), "s.csv")
