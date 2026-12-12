"""One row without a negative amount: its sign needs an opening balance or a written sign."""

from decimal import Decimal

import pytest

from .test_left_out_rows import outcome, parse

HEADER = "Date;Description;Amount;Balance\n"


@pytest.mark.req("REQ-08")
@pytest.mark.parametrize("amount", ["950,00", "1050,00"])
def test_one_unsigned_row_is_a_guess(amount):
    assert outcome("a.csv", f"{HEADER}2024-03-05;Rent;{amount};1050,00\n") == ("needs_review", ["signs_verified"])
    text = f"{HEADER}2024-03-05;Rent;{amount};1050,00\n;Closing balance;;1050,00\n"
    assert outcome("a.csv", text) == ("needs_review", ["signs_verified"])


@pytest.mark.req("REQ-08")
@pytest.mark.parametrize(("opening", "amount"), [("2000,00", "-950.00"), ("100,00", "950.00")])
def test_an_opening_balance_gives_one_unsigned_row_its_sign(opening, amount):
    result = parse("a.csv", f"{HEADER};Opening balance;;{opening}\n2024-03-05;Rent;950,00;1050,00\n")
    assert result.report is not None
    assert [t.amount for t in result.report.transactions] == [Decimal(amount)]
    assert result.metadata.status == "ok"


@pytest.mark.req("REQ-08")
@pytest.mark.parametrize("row", ["-950,00;1050,00", "+950,00;1050,00", "950,00 CR;1050,00"])
def test_one_row_with_a_written_sign_stays_ok(row):
    assert outcome("a.csv", f"{HEADER}2024-03-05;Rent;{row}\n") == ("ok", [])
