from __future__ import annotations

import io
import re
from pathlib import Path

import pytest
from rich.console import Console

from adapters.cli import parsing, wording
from adapters.cli.tests.test_cli_format import parse
from adapters.mcp.tests.test_mcp import hb_csv, txns
from domain.kernel.errors import Code

ROOT = Path(__file__).resolve().parents[4]


def broken_balance() -> bytes:
    rows = txns()
    d, text, amount, balance = rows[3]
    rows[3] = (d, text, amount, balance + 5)
    return hb_csv(rows)


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    path = tmp_path / "in"
    path.mkdir()
    (path / "a.csv").write_bytes(hb_csv(txns()))
    (path / "b.csv").write_bytes(broken_balance())
    (path / "c.csv").write_bytes(b"")
    return path


@pytest.fixture
def screens(monkeypatch: pytest.MonkeyPatch) -> tuple[io.StringIO, io.StringIO]:
    out, err = io.StringIO(), io.StringIO()
    monkeypatch.setattr(parsing, "console", Console(file=out, width=300))
    monkeypatch.setattr(parsing, "err_console", Console(file=err, width=300))
    return out, err


@pytest.mark.req("REQ-16")
def test_each_file_shows_its_result_as_it_ends(tmp_path: Path, folder: Path, screens: tuple[io.StringIO, io.StringIO]):
    _, err = screens
    assert parse(tmp_path, folder).exit_code == 1
    lines = err.getvalue().splitlines()
    assert lines[0].startswith(f"Parsing 3 file(s) from {folder}")
    assert lines[1].startswith("✓ [1/3] a.csv  verified · 6 rows · Handelsbanken")
    assert lines[2].startswith("! [2/3] b.csv  needs review")
    assert "reason(s), listed below" in lines[2]
    assert lines[3] == "✗ [3/3] c.csv  failed: the file is empty [empty_file]"


@pytest.mark.req("REQ-16")
def test_the_end_shows_plain_reasons_a_summary_and_the_outputs(
    tmp_path: Path, folder: Path, screens: tuple[io.StringIO, io.StringIO]
):
    out, _ = screens
    assert parse(tmp_path, folder).exit_code == 1
    text = out.getvalue()
    assert "b.csv: a balance does not follow from the row before it [balance_chain]" in text
    assert "3 file(s): 1 verified, 1 needs review, 1 failed" in text
    outputs = re.findall(r"^outputs: (\S+) → (\S+)/ \(parsed.csv, report.json\)$", text, re.MULTILINE)
    assert [name for name, _ in outputs] == ["a.csv", "b.csv"]
    assert all((Path(job) / "parsed.csv").is_file() for _, job in outputs)
    assert "STP" not in text
    assert f"see every run with: make app dash DB={tmp_path / 'out'}/ocr-reader.db" in text
    assert "ocr-reader dash" not in text


@pytest.mark.req("REQ-16")
@pytest.mark.parametrize(("out", "tail"), [("out", "make app dash"), ("/x/y", "make app dash DB=/x/y/ocr-reader.db")])
def test_the_next_line_names_the_make_command_for_the_run_store(out: str, tail: str):
    from adapters.cli.parsing import next_line

    assert next_line(Path(out)).endswith(f"see every run with: {tail}")


@pytest.mark.req("REQ-16")
def test_the_table_hides_columns_that_say_nothing(
    tmp_path: Path, folder: Path, screens: tuple[io.StringIO, io.StringIO]
):
    out, _ = screens
    parse(tmp_path, folder)
    header = next(line for line in out.getvalue().splitlines() if "file" in line and "result" in line)
    assert "model calls" not in header
    assert "accuracy" not in header
    assert "read by" in header


@pytest.mark.req("REQ-16")
def test_machine_formats_print_no_progress_lines(tmp_path: Path, screens: tuple[io.StringIO, io.StringIO]):
    _, err = screens
    path = tmp_path / "a.csv"
    path.write_bytes(hb_csv(txns()))
    assert parse(tmp_path, path, "--format", "json").exit_code == 0
    assert "Parsing" not in err.getvalue()
    assert "[1/1]" not in err.getvalue()


def documented_gates() -> set[str]:
    text = (ROOT / "docs/architecture.md").read_text(encoding="utf-8")
    table = text.split("## Gates", 1)[1].split("\n## ", 1)[0]
    return {
        name
        for line in table.splitlines()
        if line.startswith("| `")
        for name in re.findall(r"`([a-z_]+)`", line.split("|")[1])
    }


def gates_in_code() -> set[str]:
    found: set[str] = set()
    for path in (ROOT / "src/domain").rglob("*.py"):
        if "tests" not in path.parts:
            source = path.read_text(encoding="utf-8")
            found |= set(re.findall(r'Gate\(\s*name="([a-z_]+)"', source))
            found |= set(re.findall(r'^[A-Z_]+ = "([a-z_]+)"$', source, re.MULTILINE)) & set(wording.GATE_TEXT)
    return found


@pytest.mark.req("REQ-16")
def test_every_gate_and_error_code_has_plain_words():
    assert documented_gates() <= set(wording.GATE_TEXT)
    assert gates_in_code() <= set(wording.GATE_TEXT)
    assert set(Code) <= set(wording.ERROR_TEXT)


@pytest.mark.req("REQ-16")
@pytest.mark.parametrize(
    ("reason", "text"),
    [
        (
            "model_text_verified",
            "the model read these rows from an image; check names and descriptions [model_text_verified]",
        ),
        ("balance_chain: 1 break(s)", "a balance does not follow from the row before it [balance_chain] (1 break(s))"),
        ("something_new: x", "something_new: x"),
    ],
)
def test_a_reason_reads_as_a_sentence_with_its_gate_name(reason: str, text: str):
    assert wording.reason_text(reason) == text
