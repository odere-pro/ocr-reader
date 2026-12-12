"""What the place of a printed balance line proves: the sign of the oldest row and the direction of one day's rows."""

from decimal import Decimal

import pytest

from domain import gates

from .test_normalise_signs import _amounts, _norm


def opening(value):
    return ["", "Opening balance", "", value]


def closing(value):
    return ["", "Closing balance", "", value]


def row(day, text, amount, balance):
    return [f"2026-10-{day:02d}", text, amount, balance]


def failed(n):
    return [f.split(":")[0] for f in gates.failures(gates.evaluate(n))]


CARRIED = [row(5, "A", "10,00", "10,00"), row(6, "B", "10,00", "20,00"), closing("20,00"), opening("20,00"),
           row(7, "C", "10,00", "10,00"), row(8, "D", "100,00", "110,00"), closing("110,00")]  # fmt: skip


@pytest.mark.req("REQ-11")
@pytest.mark.parametrize("lines", [CARRIED, CARRIED[::-1]], ids=["oldest first", "newest first"])
def test_an_opening_carried_from_an_earlier_page_does_not_give_row_one_its_sign(lines):
    n = _norm(lines)
    assert n.unverified_signs == 1
    assert "signs_verified" in failed(n)


@pytest.mark.req("REQ-11")
def test_an_opening_after_the_rows_that_equals_a_running_balance_proves_no_sign():
    assert _norm([*CARRIED[:2], opening("20,00"), closing("20,00")]).unverified_signs == 1


@pytest.mark.req("REQ-11")
@pytest.mark.parametrize("newest_first", [False, True])
def test_the_opening_before_row_one_proves_its_sign_whatever_the_pages_carry(newest_first):
    lines = [opening("0,00"), *CARRIED]
    n = _norm(lines[::-1] if newest_first else lines)
    assert (_amounts(n), failed(n)) == (["10.00", "10.00", "-10.00", "100.00"], [])
    assert (n.opening_balance, n.closing_balance) == (Decimal(0), Decimal("110.00"))


@pytest.mark.req("REQ-11")
@pytest.mark.parametrize("newest_first", [False, True])
def test_a_net_zero_file_with_its_opening_before_row_one_stays_ok(newest_first):
    lines = [opening("100,00"), row(1, "A", "10,00", "90,00"), row(2, "B", "10,00", "100,00"), closing("100,00")]
    n = _norm(lines[::-1] if newest_first else lines)
    assert (_amounts(n), failed(n)) == (["-10.00", "10.00"], [])


TIE = [row(2, "C", "10,00", "-60,00"), row(2, "B", "10,00", "-50,00"), row(2, "A", "10,00", "-40,00")]


@pytest.mark.req("REQ-11")
@pytest.mark.parametrize("lines", [[*TIE, opening("-50,00")], [opening("-50,00"), *TIE]], ids=["below", "above"])
def test_rows_of_one_day_that_fit_both_directions_with_other_signs_are_flagged(lines):
    assert failed(_norm(lines)) == ["signs_verified"]


@pytest.mark.req("REQ-11")
def test_balance_lines_around_the_rows_settle_the_direction_of_one_day():
    n = _norm([closing("-60,00"), *TIE, opening("-50,00")])
    assert (n.info.source_order, _amounts(n), failed(n)) == ("descending", ["10.00", "-10.00", "-10.00"], [])
    n = _norm([opening("-50,00"), *TIE, closing("-40,00")])
    assert (n.info.source_order, _amounts(n), failed(n)) == ("ascending", ["-10.00", "10.00", "10.00"], [])


SIGNED_TIE = [row(2, "Refund", "10,00", "20,00"), row(2, "Fee", "-10,00", "10,00")]


@pytest.mark.req("REQ-11")
def test_signed_rows_of_one_day_newest_first_stay_ok():
    n = _norm([closing("20,00"), *SIGNED_TIE, opening("20,00")])
    assert (n.info.source_order, failed(n)) == ("descending", [])
    assert [t.description for t in n.transactions] == ["Fee", "Refund"]


@pytest.mark.req("REQ-11")
def test_a_chain_that_holds_both_ways_is_read_in_date_order():
    n = _norm([row(3, "Refund", "10,00", "20,00"), row(2, "Fee", "-10,00", "10,00")])
    assert (n.info.source_order, n.opening_balance, failed(n)) == ("descending", Decimal("20.00"), [])


@pytest.mark.req("REQ-11")
@pytest.mark.parametrize(
    "lines",
    [
        [opening("10,00"), *SIGNED_TIE, closing("20,00")],
        [*SIGNED_TIE, closing("20,00")],
        [closing("20,00"), *SIGNED_TIE],
        [opening("20,00"), *SIGNED_TIE],
        [closing("10,00"), *SIGNED_TIE, opening("10,00")],
    ],
    ids=["around", "closing below", "closing above", "opening above", "newest first"],
)
def test_the_direction_is_never_chosen_to_fit_a_printed_balance(lines):
    assert "printed_balances" in failed(_norm(lines))


@pytest.mark.req("REQ-11")
@pytest.mark.parametrize(
    "lines",
    [
        [opening("1000,00"), closing("800,00"), opening("800,00"), row(2, "C", "-300,00", ""), closing("500,00")],
        [opening("800,00"), closing("900,00"), row(2, "C", "-300,00", ""), closing("500,00")],
        [opening("900,00"), opening("800,00"), row(2, "C", "-300,00", "")],
    ],
    ids=["both", "closing", "opening only"],
)
def test_without_a_running_balance_two_different_opening_or_closing_lines_fail(lines):
    assert failed(_norm(lines)) == ["printed_balances"]


@pytest.mark.req("REQ-11")
@pytest.mark.parametrize("newest_first", [False, True])
@pytest.mark.parametrize("carried", ["900,00", "850,00"])
def test_without_a_running_balance_carried_lines_count_when_all_of_them_add_up(newest_first, carried):
    mid = opening(carried) if newest_first else closing(carried)
    lines = [opening("1000,00"), row(1, "A", "-100,00", ""), mid, row(2, "B", "50,00", ""), closing("950,00")]
    n = _norm(lines[::-1] if newest_first else lines)
    assert failed(n) == ([] if carried == "900,00" else ["printed_balances"])


@pytest.mark.req("REQ-11")
def test_without_a_running_balance_a_carried_line_used_as_the_closing_one_fails():
    lines = [opening("1000,00"), row(1, "A", "-100,00", ""), closing("900,00"), row(2, "B", "50,00", ""),
             row(3, "C", "-50,00", ""), closing("950,00"), closing("900,00")]  # fmt: skip
    assert failed(_norm(lines)) == ["printed_balances"]


@pytest.mark.req("REQ-11")
def test_without_a_running_balance_a_line_repeated_on_each_page_stays_ok():
    rows = [row(2, "A", "-300,00", ""), row(3, "B", "100,00", "")]
    page = [opening("800,00"), closing("600,00")]
    assert failed(_norm([*page, rows[0], *page, rows[1]])) == []
