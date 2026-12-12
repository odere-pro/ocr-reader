"""Printed opening and closing lines: the rows must lead from one to the other, whatever else the pages repeat."""

from decimal import Decimal

import pytest

from domain import gates

from .test_normalise_signs import _norm

ROWS = [["2026-10-01", "A", "-100,00", "900,00"], ["2026-10-02", "B", "50,00", "950,00"],
        ["2026-10-03", "C", "-20,00", "930,00"]]  # fmt: skip
UNSIGNED = [[d, t, a.lstrip("-"), b] for d, t, a, b in ROWS]


def opening(value):
    return ["", "Ingående saldo", "", value]


def closing(value):
    return ["", "Utgående saldo", "", value]


def failed(n):
    return [f.split(":")[0] for f in gates.failures(gates.evaluate(n))]


@pytest.mark.req("REQ-11")
@pytest.mark.parametrize("rows", [ROWS, ROWS[::-1], ROWS[:1]], ids=["ascending", "descending", "one row"])
@pytest.mark.parametrize("line", [opening("1200,00"), closing("999,00")], ids=["opening", "closing"])
@pytest.mark.parametrize("at_top", [True, False])
def test_a_printed_balance_the_rows_contradict_fails(rows, line, at_top):
    assert failed(_norm([line, *rows] if at_top else [*rows, line])) == ["printed_balances"]


@pytest.mark.req("REQ-11")
@pytest.mark.parametrize("rows", [ROWS, ROWS[::-1]], ids=["ascending", "descending"])
@pytest.mark.parametrize("at_top", [True, False])
def test_correct_printed_balances_pass_without_an_extra_gate(rows, at_top):
    lines = [opening("1000,00"), closing("930,00")]
    n = _norm([*lines, *rows] if at_top else [*rows, *lines])
    assert failed(n) == []
    assert "printed_balances" not in {g.name for g in gates.evaluate(n)}


@pytest.mark.req("REQ-11")
@pytest.mark.parametrize("rows", [ROWS, UNSIGNED], ids=["signed", "unsigned"])
@pytest.mark.parametrize("newest_first", [False, True])
def test_balances_carried_over_a_page_break_do_not_replace_the_statement_balances(rows, newest_first):
    page1, page2 = [opening("1000,00"), rows[0], closing("900,00")], [opening("900,00"), *rows[1:], closing("930,00")]
    lines = [*page1, *page2]
    n = _norm(lines[::-1] if newest_first else lines)
    assert failed(n) == []
    assert (n.printed_opening, n.printed_closing) == (Decimal("1000.00"), Decimal("930.00"))
    assert [str(t.amount) for t in n.transactions] == ["-100.00", "50.00", "-20.00"]


@pytest.mark.req("REQ-11")
def test_carried_balances_without_a_matching_statement_opening_fail():
    assert failed(_norm([opening("1200,00"), ROWS[0], opening("900,00"), *ROWS[1:]])) == ["printed_balances"]


@pytest.mark.req("REQ-11")
def test_unsigned_rows_with_two_openings_that_both_explain_row_one_stay_unverified():
    rows = [["2026-10-01", "A", "100,00", "900,00"], ["2026-10-02", "B", "50,00", "950,00"]]
    n = _norm([opening("1000,00"), rows[0], opening("800,00"), rows[1]])
    assert n.unverified_signs == 1


@pytest.mark.req("REQ-11")
def test_without_a_balance_column_repeated_lines_stay_unproven():
    """Nothing proves which lines count."""
    bare = [[d, t, a, ""] for d, t, a, _ in ROWS]
    assert failed(_norm([opening("1000,00"), *bare, closing("930,00")])) == []
    assert failed(_norm([opening("1000,00"), *bare, closing("999,00")])) == ["opening_plus_sum_is_closing"]
    carried = [opening("1000,00"), bare[0], closing("900,00"), opening("900,00"), *bare[1:], closing("930,00")]
    assert failed(_norm(carried)) == ["opening_plus_sum_is_closing", "printed_balances"]


@pytest.mark.req("REQ-11")
def test_errors_that_cancel_between_two_statements_still_fail():
    rows = [["2026-10-01", "A", "-110,00", ""], ["2026-10-02", "B", "40,00", ""]]
    lines = [opening("1000,00"), rows[0], closing("900,00"), opening("900,00"), rows[1], closing("930,00")]
    assert failed(_norm(lines)) == ["opening_plus_sum_is_closing", "printed_balances"]


@pytest.mark.req("REQ-11")
def test_a_misread_first_row_cannot_hide_behind_a_carried_balance():
    """Truth: -100,00 from 1000,00."""
    rows = [["2026-10-01", "A", "-50,00", "900,00"], *ROWS[1:]]
    lines = [opening("1000,00"), *rows[:2], opening("950,00"), rows[2]]
    assert failed(_norm(lines)) == ["printed_balances"]


@pytest.mark.req("REQ-11")
def test_a_stray_closing_line_that_no_row_reaches_fails():
    assert failed(_norm([*ROWS[:2], closing("940,00"), ROWS[2], closing("930,00")])) == ["printed_balances"]
