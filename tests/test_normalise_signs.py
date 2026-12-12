"""Unsigned export without opening balance leaves row 1 sign unverified; not straight through."""

import pytest

from domain import gates
from domain.document import SourceTable
from domain.mapping import alias_mapping, apply_mapping
from domain.normalise import normalise
from domain.report import ModelsInfo

HEADER = ["Datum", "Text", "Belopp", "Saldo"]
ROWS = [["2026-10-01", "A", "100,00", "900,00"], ["2026-10-02", "B", "50,00", "850,00"],
        ["2026-10-03", "C", "25,00", "875,00"]]  # fmt: skip


def _norm(rows):
    m = alias_mapping(HEADER)
    assert m is not None
    table = SourceTable(page=1, index=1, header=HEADER, rows=rows)
    return normalise(apply_mapping([table], m).rows, m)


@pytest.mark.req("REQ-08")
def test_unverified_first_row_sign_is_counted_and_fails_the_gate():
    n = _norm(ROWS)
    assert n.unverified_signs == 1
    by_name = {g.name: g for g in gates.evaluate(n)}
    assert not by_name["signs_verified"].passed
    assert "row 1 sign could not be verified" in by_name["signs_verified"].detail
    assert any(f.startswith("signs_verified") for f in gates.failures(gates.evaluate(n)))


@pytest.mark.req("REQ-08")
def test_signed_statement_has_no_unverified_signs():
    n = _norm([["2026-10-01", "A", "-100,00", "900,00"], ["2026-10-02", "B", "-50,00", "850,00"]])
    assert n.unverified_signs == 0
    assert {g.name: g for g in gates.evaluate(n)}["signs_verified"].passed


OPENING = ["", "Ingående saldo", "", "1000,00"]
CLOSING = ["", "Utgående saldo", "", "875,00"]


def _amounts(n):
    return [str(t.amount) for t in n.transactions]


@pytest.mark.req("REQ-08")
@pytest.mark.parametrize("newest_first", [False, True])
@pytest.mark.parametrize("printed", ["none", "opening", "closing", "both"])
def test_only_the_opening_balance_verifies_the_first_sign_in_either_order(newest_first, printed):
    rows = [OPENING] if printed in ("opening", "both") else []
    rows = [*rows, *ROWS, *([CLOSING] if printed in ("closing", "both") else [])]
    n = _norm(rows[::-1] if newest_first else rows)
    known = printed in ("opening", "both")
    assert _amounts(n) == ["-100.00" if known else "100.00", "-50.00", "25.00"]
    assert n.unverified_signs == (0 if known else 1)
    assert n.info.source_order == ("descending" if newest_first else "ascending")
    assert {g.name: g for g in gates.evaluate(n)}["signs_verified"].passed is known


def _debits(count, start=1000):
    return [[f"2026-10-{i:02d}", f"T{i}", "10,00", f"{start - 10 * i},00"] for i in range(1, count + 1)]


@pytest.mark.req("REQ-08")
@pytest.mark.parametrize("newest_first", [False, True])
def test_opening_that_does_not_explain_row_1_leaves_its_sign_unverified(newest_first):
    rows = [["", "Ingående saldo", "", "1234,00"], *_debits(12)]
    n = _norm(rows[::-1] if newest_first else rows)
    assert _amounts(n) == ["10.00"] + ["-10.00"] * 11
    assert n.unverified_signs == 1


@pytest.mark.req("REQ-08")
def test_newest_first_equal_credits_are_not_read_as_oldest_first_debits():
    rows = [["2026-10-03", "C", "100,00", "900,00"], ["2026-10-02", "B", "100,00", "800,00"],
            ["2026-10-01", "A", "100,00", "700,00"]]  # fmt: skip
    for ordered, source in ((rows, "descending"), (rows[::-1], "ascending")):
        n = _norm(ordered)
        assert _amounts(n) == ["100.00"] * 3
        assert (n.info.source_order, n.balance_check.breaks, n.unverified_signs) == (source, 0, 1)


RISING = [["2026-10-01", "A", "100,00", "900,00"], ["2026-10-02", "B", "50,00", "950,00"],
          ["2026-10-03", "C", "20,00", "970,00"]]  # fmt: skip


@pytest.mark.req("REQ-08")
@pytest.mark.parametrize("rows", [RISING, RISING[::-1]], ids=["ascending", "descending"])
def test_rising_balance_without_a_sign_clue_leaves_the_first_row_unverified(rows):
    n = _norm(rows)
    assert (_amounts(n), n.unverified_signs) == (["100.00", "50.00", "20.00"], 1)
    assert any(f.startswith("signs_verified") for f in gates.failures(gates.evaluate(n)))


@pytest.mark.req("REQ-08")
@pytest.mark.parametrize("amount", ["+50,00", "50,00 CR"])
def test_a_written_credit_sign_verifies_a_rising_balance(amount):
    rows = [RISING[0], ["2026-10-02", "B", amount, "950,00"], RISING[2]]
    n = _norm(rows)
    assert (_amounts(n), n.unverified_signs) == (["100.00", "50.00", "20.00"], 0)


@pytest.mark.req("REQ-08")
def test_an_opening_balance_verifies_a_rising_balance():
    assert _norm([["", "Ingående saldo", "", "800,00"], *RISING]).unverified_signs == 0
    assert _norm([["", "Ingående saldo", "", "700,00"], *RISING]).unverified_signs == 1


@pytest.mark.req("REQ-08")
def test_separate_in_and_out_columns_verify_a_rising_balance():
    header = ["Datum", "Text", "Insättning", "Uttag", "Saldo"]
    m = alias_mapping(header)
    assert m is not None
    assert m.sign_convention != "signed"
    rows = [[d, t, a, "", b] for d, t, a, b in RISING]
    table = SourceTable(page=1, index=1, header=header, rows=rows)
    assert normalise(apply_mapping([table], m).rows, m).unverified_signs == 0


@pytest.mark.req("REQ-08")
def test_equal_amounts_on_one_day_need_an_opening_balance():
    """The order is credits oldest first, or debits newest first."""
    rows = [["2026-10-01", x, "100,00", b] for x, b in (("A", "700,00"), ("B", "800,00"), ("C", "900,00"))]
    assert _norm(rows).unverified_signs == 1
    n = _norm([["", "Ingående saldo", "", "600,00"], *rows])
    assert (_amounts(n), n.unverified_signs) == (["100.00"] * 3, 0)


@pytest.mark.req("REQ-08")
def test_zero_first_amount_has_no_sign_to_verify():
    n = _norm([["2026-10-01", "A", "0,00", "900,00"], *ROWS[1:]])
    assert n.unverified_signs == 0


@pytest.mark.req("REQ-08")
def test_models_info_token_fields_default_to_zero():
    m = ModelsInfo()
    assert (m.tokens_in, m.tokens_out) == (0, 0)
