"""`parse --format`: clean JSON or CSV on stdout, spinner and notes on stderr, exit codes unchanged."""

from __future__ import annotations

import gc
import io
import json
import re
import weakref
from pathlib import Path
from typing import Any

import pytest
from rich.console import Console
from typer.testing import CliRunner

from adapters.cli import parsing
from adapters.cli.app import app as cli_app
from application.pipeline import ParseStatementService
from domain.errors import ERROR_SPECS

from .test_mcp import hb_csv, txns

ESC = "\x1b]0;owned\x07"


@pytest.fixture
def statement(tmp_path: Path) -> Path:
    path = tmp_path / "hb_export.csv"
    path.write_bytes(hb_csv(txns()))
    return path


def parse(tmp_path: Path, path: Path, *args: str) -> Any:
    cfg = tmp_path / "c.toml"
    cfg.write_text(f'recipes_dir = "{tmp_path / "recipes"}"\n')
    fixed = ["--no-agents", "--no-learn", "--out", str(tmp_path / "out"), "-c", str(cfg)]
    return CliRunner().invoke(cli_app, ["parse", str(path), *fixed, *args])


def stored(tmp_path: Path, name: str) -> str:
    return next((tmp_path / "out").glob(f"*/{name}")).read_text()


@pytest.mark.req("REQ-16")
def test_json_is_the_stored_report_and_nothing_else(tmp_path: Path, statement: Path):
    res = parse(tmp_path, statement, "--format", "json")
    assert res.exit_code == 0, res.output
    assert json.loads(res.stdout) == json.loads(stored(tmp_path, "report.json"))


@pytest.mark.req("REQ-16")
def test_csv_is_the_stored_csv_and_nothing_else(tmp_path: Path, statement: Path):
    res = parse(tmp_path, statement, "--format", "csv")
    assert res.exit_code == 0, res.output
    assert res.stdout == stored(tmp_path, "parsed.csv")


@pytest.mark.req("REQ-16")
def test_table_is_the_default(tmp_path: Path, statement: Path):
    by_default = parse(tmp_path, statement)
    by_name = parse(tmp_path, statement, "--format", "table")
    assert by_default.exit_code == by_name.exit_code == 0
    seconds = re.compile(r"\d+\.\d")
    assert "outputs:" in by_default.stdout
    assert seconds.sub("", by_default.stdout) == seconds.sub("", by_name.stdout)


@pytest.mark.req("REQ-16")
@pytest.mark.parametrize("fmt", ["json", "csv"])
def test_failed_file_keeps_its_exit_code_and_an_empty_stdout(tmp_path: Path, fmt: str):
    empty = tmp_path / "e.csv"
    empty.write_bytes(b"")
    res = parse(tmp_path, empty, "--format", fmt)
    assert res.exit_code == ERROR_SPECS["empty_file"].exit_code
    assert res.stdout == ""
    assert "e.csv" in res.stderr


@pytest.mark.req("REQ-16")
@pytest.mark.parametrize("fmt", ["json", "csv"])
def test_needs_review_exits_2_with_output_and_the_reason_on_stderr(tmp_path: Path, fmt: str):
    rows = txns()
    d, text, amount, balance = rows[3]
    rows[3] = (d, text, amount, balance + 5)
    path = tmp_path / "hb_export.csv"
    path.write_bytes(hb_csv(rows))
    res = parse(tmp_path, path, "--format", fmt)
    assert res.exit_code == 2, res.output
    assert "Shop 3" in res.stdout
    assert "hb_export.csv" in res.stderr


@pytest.mark.req("REQ-16")
def test_machine_formats_refuse_a_folder(tmp_path: Path, statement: Path):
    folder = tmp_path / "in"
    folder.mkdir()
    res = parse(tmp_path, folder, "--format", "json")
    assert res.exit_code == 2
    assert res.stdout == ""
    assert not (tmp_path / "out").exists()


@pytest.mark.req("REQ-16")
def test_a_folder_keeps_no_earlier_result_in_memory(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    folder = tmp_path / "in"
    folder.mkdir()
    for n in range(4, 7):
        (folder / f"hb_{n}.csv").write_bytes(hb_csv(txns(n)))
    seen: list[weakref.ref[Any]] = []
    alive: list[int] = []
    real = ParseStatementService.parse

    def counted(self: ParseStatementService, request: Any, **kw: Any) -> Any:
        gc.collect()
        alive.append(sum(ref() is not None for ref in seen))
        result = real(self, request, **kw)
        seen.append(weakref.ref(result))
        return result

    monkeypatch.setattr(ParseStatementService, "parse", counted)
    res = parse(tmp_path, folder)
    assert res.exit_code == 0, res.output
    assert alive == [0, 0, 0]


@pytest.mark.req("REQ-16")
def test_a_folder_lists_every_file_and_its_reasons(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    out = io.StringIO()
    monkeypatch.setattr(parsing, "console", Console(file=out, width=300))
    folder = tmp_path / "in"
    folder.mkdir()
    (folder / "a.csv").write_bytes(hb_csv(txns()))
    (folder / "b.csv").write_bytes(b"")
    assert parse(tmp_path, folder).exit_code == 1
    table, reasons = out.getvalue().split("b.csv: ", 1)
    assert "a.csv" in table
    assert "failed (empty_file)" in table
    assert reasons


@pytest.mark.req("REQ-16")
def test_unknown_format_is_a_usage_error(tmp_path: Path, statement: Path):
    assert parse(tmp_path, statement, "--format", "xml").exit_code == 2


@pytest.mark.req("REQ-16")
def test_spinner_goes_to_stderr_only(tmp_path: Path, statement: Path, monkeypatch: pytest.MonkeyPatch):
    out, err = io.StringIO(), io.StringIO()
    monkeypatch.setattr(parsing, "console", Console(file=out, force_terminal=True, width=200))
    monkeypatch.setattr(parsing, "err_console", Console(file=err, force_terminal=True, width=200))
    monkeypatch.setenv("TERM", "xterm")
    assert parse(tmp_path, statement).exit_code == 0
    assert "hb_export.csv: done 100% …" in err.getvalue()
    assert "…" not in out.getvalue()


@pytest.mark.req("REQ-25")
@pytest.mark.parametrize("name", [f"a{ESC}.csv", "a[red]b.csv"], ids=["escape", "markup"])
def test_hostile_file_name_is_printed_as_text(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str):
    out, err = io.StringIO(), io.StringIO()
    monkeypatch.setattr(parsing, "console", Console(file=out, width=300))
    monkeypatch.setattr(parsing, "err_console", Console(file=err, force_terminal=True, width=300))
    path = tmp_path / name
    path.write_bytes(hb_csv(txns()))
    assert parse(tmp_path, path).exit_code == 0
    assert "\x1b]" not in out.getvalue() + err.getvalue()
    assert name.replace("\x1b", "").replace("\x07", "") in out.getvalue()


@pytest.mark.req("REQ-25")
def test_document_text_cannot_drive_a_terminal():
    assert parsing.printable("a\x1b[2J\x9bb\x7f\r\tc\n") == "a[2Jb\tc\n"


class Tty(io.StringIO):
    def isatty(self) -> bool:
        return True


@pytest.mark.req("REQ-16")
def test_machine_output_is_cleaned_on_a_terminal_and_exact_in_a_pipe(monkeypatch: pytest.MonkeyPatch):
    for stream, expected in ((Tty(), "x[2Jy"), (io.StringIO(), "x\x1b[2Jy")):
        monkeypatch.setattr("sys.stdout", stream)
        parsing.write_out("x\x1b[2Jy")
        assert stream.getvalue() == expected


@pytest.mark.req("REQ-16")
def test_the_spinner_tells_the_stage_and_never_reaches_stdout(
    tmp_path: Path, statement: Path, monkeypatch: pytest.MonkeyPatch
):
    told: list[str] = []

    class Watched(Console):
        def status(self, status: Any, **kwargs: Any) -> Any:
            shown = super().status(status, **kwargs)
            update = shown.update
            shown.update = lambda text, **kw: (told.append(str(text)), update(text, **kw))[0]  # type: ignore[method-assign]
            return shown

    monkeypatch.setattr(parsing, "err_console", Watched(file=io.StringIO(), width=200))
    res = parse(tmp_path, statement, "--format", "json")
    assert json.loads(res.stdout)
    assert told[:3] == [f"hb_export.csv: {stage} …" for stage in ("read", "extract", "transform")]


@pytest.mark.req("REQ-16")
def test_the_spinner_text_shows_a_share_and_drops_control_characters():
    assert str(parsing._doing("a\x1b.pdf", "extract", 0.375)) == "a.pdf: extract 38% …"
