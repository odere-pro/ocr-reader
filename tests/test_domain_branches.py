"""Characterization tests for branches of detect_bank, normalise, find_table, parse_amount and alias mapping that
other tests leave out. They pin current behaviour so the helpers extracted for the complexity limit change nothing."""

from datetime import date
from decimal import Decimal

import pytest

from adapters.banks.toml_registry import TomlBankRegistry
from domain.banks import detect_bank
from domain.layout import find_table
from domain.mapping import ColumnMapping, RawRow, alias_mapping
from domain.normalise import normalise
from domain.values import parse_amount

RULES = TomlBankRegistry().rules()


@pytest.mark.req("REQ-08")
@pytest.mark.parametrize(
    ("raw", "decimal", "expected"),
    [
        ("1,23,456", ".", None),
        ("1.234.567", ".", Decimal("1234567")),
        ("1.234,5,6", ",", None),
        ("1'234.50", ".", Decimal("1234.50")),
        ("12a", ".", None),
        (".50", ".", None),
        ("+", ".", None),
        ("45.00 DR", ".", Decimal("-45.00")),
        ("45.00 c", ".", Decimal("45.00")),
        ("1,234", ".", Decimal("1234")),
        ("1,234", ",", Decimal("1.234")),
        ("12-", ".", Decimal("-12")),
    ],
)
def test_parse_amount_branches(raw, decimal, expected):
    """Three or more groups must all hold three digits. Thousands groups only are valid. A decimal mark
    twice after dropping thousands marks gives None. An amount must start with a digit. Three digits
    after the other mark mean thousands.
    """
    assert parse_amount(raw, decimal) == expected


def _row(n, **values):
    return RawRow(values=values, extra={}, page=1, row=n, text=" | ".join(values.values()))


@pytest.mark.req("REQ-08")
def test_normalise_reports_amount_balance_and_value_date_errors():
    m = alias_mapping(["Datum", "Valutadag", "Text", "Belopp", "Saldo"])
    assert m is not None
    rows = [
        _row(1, booking_date="2026-10-01", value_date="2026-10-01", description="A", amount="abc", balance="1,00"),
        _row(2, booking_date="2026-10-02", value_date="2026-10-02", description="B", amount="5,00", balance="x"),
        _row(3, booking_date="2026-10-03", value_date="soon", description="C", amount="6,00", balance=""),
    ]
    n = normalise(rows, m)
    assert n.parse_errors == [
        "page 1 row 1: amount 'abc'",
        "page 1 row 2: balance 'x'",
        "page 1 row 3: value_date 'soon'",
    ]
    assert [t.amount for t in n.transactions] == [Decimal("5.00"), Decimal("6.00")]
    assert n.opening_balance is None
    assert n.closing_balance is None


@pytest.mark.req("REQ-08")
def test_normalise_currency_sources_and_period_flags():
    m = alias_mapping(["Datum", "Text", "Belopp", "Saldo"])
    assert m is not None
    rows = [_row(1, booking_date="2026-10-01", description="A", amount="-5,00 EUR", balance="95,00 EUR"),
            _row(2, booking_date="2026-12-01", description="B", amount="10,00 EUR", balance="105,00 EUR")]  # fmt: skip
    n = normalise(rows, m, default_currency="SEK", period=(date(2026, 10, 1), date(2026, 10, 31)), account="1")
    assert (n.info.currency_source, n.currency) == ("amount", "EUR")
    assert n.opening_balance == Decimal("100.00")
    assert n.closing_balance == Decimal("105.00")
    assert n.date_check.flagged == 1
    assert "outside the statement period" in n.date_check.details[0]
    plain = [_row(1, booking_date="2026-10-01", description="A", amount="-5,00", balance="")]
    n = normalise(plain, m, default_currency="SEK")
    assert (n.info.currency_source, n.currency) == ("statement", "SEK")
    assert n.opening_balance is None
    assert normalise(plain, m).info.currency_source is None


@pytest.mark.req("REQ-08")
def test_normalise_currency_from_the_money_column_headers():
    header = ["Bokf dag", "Text", "Trans belopp SEK", "Saldo SEK"]
    m = ColumnMapping(header=header, targets=["booking_date", "description", "amount", "balance"])
    plain = [_row(1, booking_date="2026-10-01", description="A", amount="-5,00", balance="95,00")]
    n = normalise(plain, m, default_currency="EUR")
    assert (n.info.currency_source, n.currency) == ("header", "SEK")
    mixed = m.model_copy(update={"header": ["Bokf dag", "Text", "Belopp SEK", "Saldo EUR"]})
    assert (normalise(plain, mixed).info.currency_source, normalise(plain, mixed).currency) == (None, None)


@pytest.mark.req("REQ-08")
def test_normalise_debit_credit_with_explicit_formats():
    m = ColumnMapping(header=["Date", "Description", "Debit", "Credit"],
                      targets=["booking_date", "description", "debit", "credit"],
                      date_formats={"booking_date": "%d.%m.%Y"}, decimal_mark=",")  # fmt: skip
    rows = [_row(1, booking_date="02.10.2026", description="A", debit="1,50", credit=""),
            _row(2, booking_date="03.10.2026", description="B", debit="", credit="2,50")]  # fmt: skip
    n = normalise(rows, m)
    assert [t.amount for t in n.transactions] == [Decimal("-1.50"), Decimal("2.50")]
    assert n.info.date_formats == {"booking_date": "%d.%m.%Y"}
    assert n.info.decimal_mark == ","


@pytest.mark.req("REQ-08")
def test_find_table_equal_scores_keep_the_first_row():
    grid = [
        ["Foo", "Bar", "Baz"],
        ["2026-10-01", "x", "1,00"],
        ["Qux", "Quux", "Corge"],
        ["2026-10-02", "y", "2,00"],
    ]
    t = find_table(grid)
    assert t is not None
    assert t.header_row == 0


@pytest.mark.req("REQ-08")
def test_find_table_alias_header_beats_higher_base_score_and_pads_rows():
    grid = [
        ["Konto", "1234", ""],
        ["Datum", "Text", "Belopp"],
        ["2026-10-01", "A", "1,00", "extra"],
        [],
        ["2026-10-02", "B"],
    ]
    t = find_table(grid)
    assert t is not None
    assert (t.header_row, t.header) == (1, ["Datum", "Text", "Belopp", ""])
    assert t.rows == [["2026-10-01", "A", "1,00", "extra"], ["2026-10-02", "B", "", ""]]
    assert (t.preamble, t.row_numbers) == (["Konto 1234"], [3, 5])
    assert find_table([["a", "b"], ["c", "d"]]) is None


@pytest.mark.req("REQ-08")
def test_alias_mapping_lone_value_date_becomes_booking_date_and_typos_match():
    """The last check has no date column, so no mapping results."""
    m = alias_mapping(["Transaktlonsdatum", "Beskrivning", "Belopp (SEK)", "Kategori", ""])
    assert m is not None
    assert m.targets == ["booking_date", "description", "amount", "extra", "ignore"]
    assert alias_mapping(["Text", "Belopp"]) is None


@pytest.mark.req("REQ-09")
def test_detect_bank_accepts_strong_evidence_and_keeps_account_details():
    text = "Handelsbanken\nBIC: HANDSESS\nKontonummer: 123 456 789\nValuta: sek\nClearingnummer: 6123"
    d = detect_bank(text, [], RULES)
    assert d.accepted
    assert d.info.name == "Handelsbanken"
    assert d.info.method == "rule"
    assert d.info.bic == "HANDSESS"
    assert d.info.country == "SE"
    assert (d.account.number, d.account.currency) == ("123456789", "SEK")
    assert d.candidates[0][2] == ["BIC HANDSESS", "name 'Handelsbanken' in header text", "clearing number 6123"]


@pytest.mark.req("REQ-09")
def test_detect_bank_printed_name_overrules_clearing_only_evidence():
    d = detect_bank("Norrsken Bank\nClearingnummer: 6123", [], RULES)
    assert d.info.name is None
    assert not d.accepted
    assert d.info.evidence == ["printed name 'Norrsken Bank' differs from Handelsbanken column evidence"]
    assert d.candidates
    assert d.candidates[0][0] == "Handelsbanken"


@pytest.mark.req("REQ-09")
def test_detect_bank_with_no_evidence():
    d = detect_bank("Kontoutdrag", [], RULES)
    assert d.candidates == []
    assert d.info.name is None
    assert not d.accepted
