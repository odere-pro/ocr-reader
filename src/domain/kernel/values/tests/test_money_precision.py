from decimal import Decimal

import pytest

from adapters.readers.tests.test_camt053 import _bal, _doc, _ntry
from adapters.readers.tests.test_ofx import build_sgml
from application.pipeline.extract.stage_extract import repair_context
from domain.checks.export import export
from domain.kernel.report import StatementReport
from domain.kernel.values import MAX_AMOUNT_DIGITS, money, parse_amount
from domain.statement.normalise import normalise
from domain.statement.recipe import apply_recipe, recipe_from_mapping, sample_rows
from domain.tables.document import SourceTable
from domain.tables.mapping import alias_mapping, apply_mapping
from tests.test_bank_file_report import _parse

HEADER = ["Date", "Text", "Amount", "Balance"]
ROWS = [["2026-10-01", "A", "-1.005", "98.995"], ["2026-10-02", "B", "12.5", "111.495"],
        ["2026-10-03", "C", "0.505", "112.000"]]  # fmt: skip


def _norm(rows, **hints):
    m = alias_mapping(HEADER)
    assert m is not None
    m = m.model_copy(update=hints)
    return normalise(apply_mapping([SourceTable(page=1, index=1, header=HEADER, rows=rows)], m).rows, m)


@pytest.mark.req("REQ-08")
@pytest.mark.parametrize(
    ("raw", "stored"),
    [("12.5", "12.50"), ("1.005", "1.005"), ("1.000", "1.00"), ("-7", "-7.00"), ("1.23450", "1.2345"),
     ("1E+3", "1000.00"), ("0", "0.00"), ("12345678901234567890123456789012.5", "12345678901234567890123456789012.50")],
)  # fmt: skip
def test_money_keeps_two_or_more_real_decimals(raw, stored):
    assert str(money(Decimal(raw))) == stored


@pytest.mark.req("REQ-08")
def test_stored_amounts_keep_three_decimals_and_balance_checks_hold_on_them():
    n = _norm(ROWS, decimal_mark=".")
    stored = [(str(t.amount), str(t.balance)) for t in n.transactions]
    assert stored == [("-1.005", "98.995"), ("12.50", "111.495"), ("0.505", "112.00")]
    assert [t.balance_verified for t in n.transactions] == [None, True, True]
    for before, t in zip(n.transactions, n.transactions[1:], strict=False):
        assert before.balance is not None
        assert before.balance + t.amount == t.balance
    assert (n.balance_check.breaks, str(n.opening_balance)) == (0, "100.00")


@pytest.mark.req("REQ-08")
def test_csv_samples_and_repair_context_show_the_stored_digits():
    n = _norm(ROWS, decimal_mark=".")
    report = StatementReport(transactions=n.transactions)
    assert ",-1.005,,98.995," in export.standard_csv(report)
    assert ";-1,005;98,995;" in export.dialect_csv(report, "handelsbanken")
    first = sample_rows(n.transactions)[0]
    assert (first["amount"], first["balance"]) == ("-1.005", "98.995")
    n.transactions[0].source_page = 2
    n.transactions[1].source_page = 3
    assert repair_context(n, 3).expected_opening_balance == "98.995"


@pytest.mark.req("REQ-08")
def test_transaction_id_is_keyed_on_two_decimals():
    ids = {_norm([["2026-10-01", "A", raw, ""]]).transactions[0].transaction_id for raw in ("5", "5.0", "5.00")}
    assert len(ids) == 1


@pytest.mark.req("REQ-08")
def test_camt_three_decimal_amounts_are_not_thousands():
    data = _doc(
        _bal("OPBD", "100.000", "CRDT")
        + _ntry("1.005", "DBIT", "2024-03-01", "2024-03-01", "Coffee")
        + _ntry("12.500", "CRDT", "2024-03-02", "2024-03-02", "Refund")
        + _bal("CLBD", "111.495", "CRDT")
    )
    result = _parse("stmt.xml", data)
    assert [str(t.amount) for t in result.report.transactions] == ["-1.005", "12.50"]
    assert (result.report.opening_balance, result.report.closing_balance) == (Decimal(100), Decimal("111.495"))
    assert result.metadata.normalisation.decimal_mark == "."


@pytest.mark.req("REQ-08")
def test_ofx_three_decimal_amounts_are_not_thousands():
    txns = [("20260901", "", "-1.005", "F1", "Coffee", ""), ("20260902", "", "12.500", "F2", "Refund", "")]
    assert [str(t.amount) for t in _parse("export.ofx", build_sgml(txns)).report.transactions] == ["-1.005", "12.50"]


@pytest.mark.req("REQ-08")
@pytest.mark.parametrize(
    ("kind", "amount"), [("camt053", "1.005"), ("ofx", "1.005"), ("mt940", "1.005"), ("csv", "1005.00")]
)
def test_only_bank_file_recipes_override_the_decimal_mark(kind, amount):
    m = alias_mapping(HEADER)
    assert m is not None
    recipe = recipe_from_mapping(m.model_copy(update={"decimal_mark": ","}), kind, origin="alias")
    table = SourceTable(page=1, index=1, header=HEADER, rows=[["2026-10-01", "A", "1.005", ""]])
    run = apply_recipe([table], recipe)
    assert run is not None
    assert str(run.normalised.transactions[0].amount) == amount


@pytest.mark.req("REQ-08")
def test_an_amount_longer_than_the_digit_limit_is_unreadable():
    assert parse_amount("9" * MAX_AMOUNT_DIGITS) == Decimal("9" * MAX_AMOUNT_DIGITS)
    assert parse_amount("9" * (MAX_AMOUNT_DIGITS + 1)) is None
