import csv
import io
import json
from datetime import date
from decimal import Decimal

import pytest

from domain.checks.export import HOST_COLUMNS, host_csv, plain_text, standard_csv
from domain.kernel.report import CSV_COLUMNS, AccountInfo, AccountStatement, BankInfo, StatementReport, Transaction
from domain.kernel.values import normalize_text

ADDED = ("bank_key", "description_raw", "account_number", "raw")


def _tx(index: int, **kw) -> Transaction:
    base = {
        "transaction_id": f"t{index}",
        "booking_date": date(2024, 1, 2),
        "description": "shop",
        "amount": Decimal("-10.00"),
        "account_index": index,
    }
    return Transaction(**{**base, **kw})


def _report(*txs: Transaction, columns=("Date", "Text")) -> StatementReport:
    return StatementReport(
        bank=BankInfo(name="Test Bank", key="test-bank"),
        accounts=[
            AccountStatement(account=AccountInfo(number="NUM-0", iban="IBAN-0")),
            AccountStatement(account=AccountInfo(number="NUM-1")),
        ],
        source_columns=list(columns),
        transactions=list(txs),
    )


def _rows(report: StatementReport) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO(host_csv(report, "f.csv"))))


@pytest.mark.req("REQ-12")
def test_header_is_standard_columns_then_the_four_added_ones():
    header = next(csv.reader(io.StringIO(host_csv(_report(_tx(0))))))
    assert header == [*CSV_COLUMNS, *ADDED]
    assert tuple(header) == HOST_COLUMNS


@pytest.mark.req("REQ-12")
def test_each_row_has_the_added_columns_of_its_own_account():
    rows = _rows(_report(_tx(0, raw=["a", "b"]), _tx(1, raw=["c", "d"])))
    assert [r["account_number"] for r in rows] == ["NUM-0", "NUM-1"]
    assert all(r["bank_key"] == "test-bank" for r in rows)
    assert all(set(ADDED) <= set(r) for r in rows)


@pytest.mark.req("REQ-12")
def test_description_raw_keeps_spaces_and_line_breaks():
    raw = "a  b\nc"
    normalised = normalize_text(raw)
    assert normalised != raw
    row = _rows(_report(_tx(0, description=normalised, description_raw=raw)))[0]
    assert row["description"] == normalised
    assert row["description_raw"] == raw
    assert "  " in row["description_raw"]
    assert "\n" in row["description_raw"]


@pytest.mark.req("REQ-12")
def test_account_number_is_not_the_iban():
    row = _rows(_report(_tx(0)))[0]
    assert row["account_number"] == "NUM-0"
    assert row["account"] == "IBAN-0"
    assert "IBAN-0" not in row["account_number"]


@pytest.mark.req("REQ-12")
def test_raw_is_the_json_list_of_source_cells():
    cells = ["2024-01-02", "shop"]
    row = _rows(_report(_tx(0, raw=cells)))[0]
    assert json.loads(row["raw"]) == cells
    assert len(json.loads(row["raw"])) == 2


@pytest.mark.req("REQ-12")
def test_description_raw_formula_start_is_quoted_and_reversible():
    row = _rows(_report(_tx(0, description_raw="=1+1")))[0]
    assert row["description_raw"] == "'=1+1"
    assert plain_text(row["description_raw"]) == "=1+1"


@pytest.mark.req("REQ-12")
def test_raw_with_formula_first_cell_has_no_formula_start():
    cells = ["=1+1", "shop"]
    row = _rows(_report(_tx(0, raw=cells)))[0]
    assert row["raw"][0] not in "=+-@\t\r\n"
    assert json.loads(plain_text(row["raw"])) == cells


@pytest.mark.req("REQ-12")
def test_standard_csv_has_no_host_columns():
    header = next(csv.reader(io.StringIO(standard_csv(_report(_tx(0))))))
    assert header == list(CSV_COLUMNS)
    assert not set(ADDED) & set(header)
