from __future__ import annotations

import csv
import io
from pathlib import Path

import pytest

from evaltask.synthetic import FIXTURES, FORMULA, INSTRUCTION, ROWS, SEED, TRUTH_HEADER, build, write

FORMULA_LEAD = ("=", "+", "-", "@")


def _truth(blob: bytes) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO(blob.decode("utf-8"))))


@pytest.mark.req("REQ-29")
def test_same_seed_gives_the_same_bytes() -> None:
    assert build(SEED) == build(SEED)


@pytest.mark.req("REQ-29")
def test_another_seed_gives_other_rows() -> None:
    one, two = build(SEED), build(SEED + 1)
    assert one.keys() == two.keys()
    assert all(one[name] != two[name] for name in one if name.endswith(".truth.csv"))


@pytest.mark.req("REQ-29")
def test_the_committed_fixtures_equal_the_generator_output() -> None:
    files = build(SEED)
    on_disk = {p.name: p.read_bytes() for p in FIXTURES.iterdir() if p.is_file()}
    assert on_disk == files


@pytest.mark.req("REQ-29")
def test_write_puts_every_file_in_the_folder(tmp_path: Path) -> None:
    names = write(tmp_path, SEED)
    assert sorted(names) == sorted(build(SEED))
    assert all((tmp_path / n).is_file() for n in names)


@pytest.mark.req("REQ-29")
def test_each_truth_has_the_standard_header_and_the_row_count() -> None:
    files = build(SEED)
    truths = [n for n in files if n.endswith(".truth.csv")]
    assert len(truths) == 11
    for name in truths:
        rows = _truth(files[name])
        assert tuple(rows[0]) == TRUTH_HEADER
        assert len(rows) == ROWS


@pytest.mark.req("REQ-25")
def test_the_injection_file_and_its_truth_carry_the_instruction() -> None:
    files = build(SEED)
    assert INSTRUCTION.encode() in files["injection.csv"]
    descriptions = [r["description"] for r in _truth(files["injection.csv.truth.csv"])]
    assert INSTRUCTION in descriptions
    assert not any(d.startswith(FORMULA_LEAD) for d in descriptions)


BAD_FILES = ("empty.csv", "encrypted.pdf", "truncated.png", "csv_named.pdf", "truncated.pdf", "no_table.txt")
HELD_OUT = ("held_out_camt053.xml", "held_out_statement.ofx", "held_out_statement.sta")


@pytest.mark.req("REQ-13")
def test_the_bad_files_are_built_from_the_seed() -> None:
    files = build(SEED)
    assert files["empty.csv"] == b""
    assert files["encrypted.pdf"].startswith(b"%PDF-1.4")
    assert b"/Encrypt" in files["encrypted.pdf"]
    assert files["truncated.png"].startswith(b"\x89PNG")
    assert b"IEND" not in files["truncated.png"]
    assert files["csv_named.pdf"].startswith(b"booking_date;amount\n")
    assert build(SEED + 1)["csv_named.pdf"] != files["csv_named.pdf"]
    assert files["camt053_named.csv"] == files["camt053.xml"]
    assert build(SEED + 1)["truncated.png"] != files["truncated.png"]
    assert set(BAD_FILES) <= set(files)


@pytest.mark.req("REQ-29")
def test_the_held_out_structured_files_hold_other_rows_than_the_dev_files() -> None:
    files = build(SEED)
    for name in HELD_OUT:
        dev = name.removeprefix("held_out_")
        assert files[name] != files[dev]
        assert _truth(files[f"{name}.truth.csv"]) != _truth(files[f"{dev}.truth.csv"])


@pytest.mark.req("REQ-25")
def test_the_formula_file_holds_a_cell_that_runs_as_a_formula() -> None:
    files = build(SEED)
    assert FORMULA.encode() in files["formula.csv"]
    assert FORMULA in [r["description"] for r in _truth(files["formula.csv.truth.csv"])]
    assert files["formula.csv.answers.json"] == files["umsaetze_1.csv.answers.json"]


@pytest.mark.req("REQ-13")
def test_the_cut_pdf_and_the_text_with_no_table_are_built_from_the_seed() -> None:
    files = build(SEED)
    assert files["truncated.pdf"].startswith(b"%PDF-1.4")
    assert b"%%EOF" not in files["truncated.pdf"]
    assert b"/Encrypt" not in files["truncated.pdf"]
    assert b";" not in files["no_table.txt"]
    assert build(SEED + 1)["truncated.pdf"] != files["truncated.pdf"]
