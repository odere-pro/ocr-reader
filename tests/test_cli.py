"""``inspect`` and ``validate`` CLI commands call the inbound ports (no model) and map typed errors to exits."""

from __future__ import annotations

import importlib
import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from adapters.cli.app import app as cli_app
from domain.errors import ERROR_SPECS

cli_module = importlib.import_module("adapters.cli.app")
CSV = "booking_date,amount,description,currency\n2024-01-02,-12.50,Coffee,SEK\n2024-01-03,100.00,Salary,SEK\n"


def run(*args: str):
    return CliRunner().invoke(cli_app, list(args))


@pytest.mark.req("REQ-16")
def test_commands_are_registered_and_app_stays_small():
    assert {"inspect", "validate"} <= cli_module.COMMANDS
    assert cli_module.__file__ is not None
    assert len(Path(cli_module.__file__).read_text().splitlines()) <= 350


@pytest.mark.req("REQ-16")
def test_inspect_prints_json_and_exits_zero(tmp_path: Path):
    f = tmp_path / "s.csv"
    f.write_text(CSV)
    res = run("inspect", str(f), "--out", str(tmp_path / "out"))
    assert res.exit_code == 0, res.output
    body = json.loads(res.stdout)
    assert body["file_type"] == "csv"
    assert body["data_rows"] == 2
    assert body["filename"] == "s.csv"


@pytest.mark.req("REQ-16")
def test_inspect_empty_file_maps_to_exit_3(tmp_path: Path):
    f = tmp_path / "e.csv"
    f.write_bytes(b"")
    res = run("inspect", str(f), "--out", str(tmp_path / "out"))
    assert res.exit_code == ERROR_SPECS["empty_file"].exit_code == 3
    assert json.loads(res.stdout)["error"]["code"] == "empty_file"


@pytest.mark.req("REQ-16")
def test_validate_prints_quality_json(tmp_path: Path):
    f = tmp_path / "s.csv"
    f.write_text(CSV)
    res = run("validate", str(f), "--out", str(tmp_path / "out"))
    assert res.exit_code in (0, 2), res.output
    body = json.loads(res.stdout)
    assert body["rows"] == 2
    assert body["parse_errors"] == 0


@pytest.mark.req("REQ-16")
def test_validate_unmappable_columns_maps_to_exit_4(tmp_path: Path):
    f = tmp_path / "x.csv"
    f.write_text("foo,bar\n1,2\n3,4\n")
    res = run("validate", str(f), "--out", str(tmp_path / "out"))
    assert res.exit_code in (ERROR_SPECS["mapping_failed"].exit_code, ERROR_SPECS["no_table_found"].exit_code)
    assert json.loads(res.stdout)["error"]["code"] in ("mapping_failed", "no_table_found")


@pytest.mark.req("REQ-16")
def test_validate_empty_csv_maps_to_exit_3(tmp_path: Path):
    f = tmp_path / "e.csv"
    f.write_text("  \n")
    res = run("validate", str(f), "--out", str(tmp_path / "out"))
    assert res.exit_code == 3
    assert json.loads(res.stdout)["error"]["code"] == "empty_file"


@pytest.mark.req("REQ-16")
@pytest.mark.parametrize("command", ["inspect", "validate"])
def test_missing_file_is_a_usage_error(tmp_path: Path, command: str):
    assert run(command, str(tmp_path / "nope.csv")).exit_code == 2


@pytest.mark.req("REQ-16")
def test_parse_command_records_interface_cli(tmp_path: Path, monkeypatch):
    import ocr_reader

    from .test_use_case import service

    svc, _store, _events = service()
    results = []
    real_parse = svc.parse
    monkeypatch.setattr(svc, "parse", lambda request, **_: results.append(real_parse(request)) or results[-1])
    monkeypatch.setattr(ocr_reader, "build_service", lambda *a, **k: svc)
    f = tmp_path / "s.csv"
    f.write_text(CSV)
    run("parse", str(f), "--out", str(tmp_path / "out"))
    assert [r.metadata.interface for r in results] == ["cli"]


def capture_parse(monkeypatch) -> list:
    """Requests the parse command sends to the service."""
    import ocr_reader

    from .test_use_case import service

    svc, _store, _events = service()
    seen: list = []
    real_parse = svc.parse
    monkeypatch.setattr(svc, "parse", lambda request, **_: seen.append(request) or real_parse(request))
    monkeypatch.setattr(ocr_reader, "build_service", lambda *a, **k: svc)
    return seen


@pytest.mark.req("REQ-16")
def test_parse_command_maps_the_reading_options(tmp_path: Path, monkeypatch):
    seen = capture_parse(monkeypatch)
    f = tmp_path / "s.csv"
    f.write_text(CSV)
    given = ["--month-first", "--currency", "EUR", "--timeout", "30", "--use-cache"]
    run("parse", str(f), "--out", str(tmp_path / "out"), *given)
    options = seen[0].options
    assert (options.day_first, options.default_currency, options.timeout_s, options.use_cache) == (
        False, "EUR", 30.0, True,
    )  # fmt: skip


@pytest.mark.req("REQ-16")
def test_parse_command_defaults_are_the_library_defaults(tmp_path: Path, monkeypatch):
    from application.ports import ParseOptions

    seen = capture_parse(monkeypatch)
    f = tmp_path / "s.csv"
    f.write_text(CSV)
    run("parse", str(f), "--out", str(tmp_path / "out"))
    assert seen[0].options == ParseOptions()


@pytest.mark.req("REQ-16")
@pytest.mark.parametrize(("option", "value"), [("--currency", "eur"), ("--timeout", "0"), ("--timeout", "nan")])
def test_parse_command_refuses_a_bad_option_before_a_run(tmp_path: Path, monkeypatch, option: str, value: str):
    seen = capture_parse(monkeypatch)
    f = tmp_path / "s.csv"
    f.write_text(CSV)
    res = run("parse", str(f), "--out", str(tmp_path / "out"), option, value)
    assert res.exit_code == ERROR_SPECS["invalid_request"].exit_code == 64
    assert res.stdout == ""
    assert res.stderr
    assert seen == []
