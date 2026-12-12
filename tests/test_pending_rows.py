"""Rows not booked yet whose printed balances continue the booked chain: proven, so they alone never need review."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date

import pytest

from domain.document import SourceTable
from domain.gates import evaluate
from domain.mapping import alias_mapping
from domain.recipe import apply_recipe, recipe_from_mapping

from .test_left_out_rows import outcome, parse

HEAD = "Reskontradatum;Transaktionsdatum;Text;Belopp;Saldo"
KIOSK = ";2026-10-31;Prel KIOSK MANEN;-28,5;9926,5"
BAGERI = ";2026-10-31;Prel BAGERI SOLROS;-45;9955"
BOOKED = (
    "2026-10-30;2026-10-29;ICA NARA TESTBY;-450,46;10000",
    "2026-10-30;2026-10-29;CAFE SOLROS*12/OKT;-561;10450,46",
    "2026-10-29;2026-10-29;Swish Test Person;1200;11011,46",
    "2026-10-28;2026-10-28;HYRA BRF TESTGARDEN;-7500,5;9811,46",
)
LEFT_OUT = ("needs_review", ["rows_left_out"])


def _text(rows: Sequence[str]) -> str:
    return "\n".join([HEAD, *rows]) + "\n"


@pytest.mark.req("REQ-11")
@pytest.mark.parametrize("step", [1, -1], ids=["newest-first", "oldest-first"])
def test_pending_rows_that_continue_the_chain_at_the_newest_end_are_proven(step: int):
    result = parse("hb.csv", _text([KIOSK, BAGERI, *BOOKED][::step]))

    assert (result.metadata.status, result.metadata.quality.review_reasons) == ("ok", [])
    assert result.report.pending_rows == 2
    assert [t.booking_date for t in result.report.transactions] == [
        date(2026, 10, 28), date(2026, 10, 29), date(2026, 10, 30), date(2026, 10, 30)
    ]  # fmt: skip
    assert str(result.report.closing_balance) == "10000.00"


@pytest.mark.req("REQ-11")
@pytest.mark.parametrize(
    "rows",
    [
        pytest.param([KIOSK.replace("9926,5", "9926,4"), BAGERI, *BOOKED], id="newest-link-broken"),
        pytest.param([KIOSK, BAGERI.replace("-45", "-46"), *BOOKED], id="link-to-the-booked-row-broken"),
        pytest.param([BAGERI, KIOSK, *BOOKED], id="wrong-order"),
        pytest.param([*BOOKED, ";2026-10-31;Prel KIOSK MANEN;-28,5;9783", BAGERI], id="oldest-end"),
        pytest.param([*BOOKED, ";2026-10-31;Prel X;-1;9810,46"], id="one-at-the-oldest-end"),
        pytest.param([BOOKED[0], ";2026-10-31;Prel X;-1;9999", *BOOKED[1:]], id="middle"),
        pytest.param([KIOSK, BOOKED[0], BAGERI, *BOOKED[1:]], id="one-end-one-middle"),
        pytest.param([KIOSK.replace("9926,5", ""), BAGERI, *BOOKED], id="newest-without-balance"),
        pytest.param([KIOSK, BAGERI.replace("9955", ""), *BOOKED], id="inner-without-balance"),
        pytest.param([KIOSK, BAGERI.replace("9955", "n/a"), *BOOKED], id="unreadable-balance"),
        pytest.param([KIOSK, BAGERI, BOOKED[0]], id="one-booked-row-is-no-chain"),
        pytest.param([KIOSK, ";;Prel BAGERI SOLROS;-45;9955", *BOOKED], id="no-value-date"),
    ],
)
def test_pending_rows_that_prove_nothing_need_review(rows: list[str]):
    assert outcome("hb.csv", _text(rows)) == LEFT_OUT


@pytest.mark.req("REQ-11")
def test_a_broken_booked_chain_proves_no_pending_row():
    status, failed = outcome("hb.csv", _text([KIOSK, BAGERI, *BOOKED[:2], BOOKED[3]]))

    assert status == "needs_review"
    assert {"balance_chain", "rows_left_out"} <= set(failed)


@pytest.mark.req("REQ-11")
@pytest.mark.parametrize(
    "rows",
    [
        pytest.param([KIOSK.replace("10-31", "10-28"), BAGERI, *BOOKED], id="earlier-than-the-newest-booked-row"),
        pytest.param([KIOSK, BAGERI, BOOKED[0].replace("2026-10-29", ""), *BOOKED[1:]], id="booked-without-value-date"),
    ],
)
def test_the_value_dates_do_not_decide(rows: list[str]):
    """A pending card purchase may be older than an instant transfer that is booked already."""
    assert outcome("hb.csv", _text(rows)) == ("ok", [])


@pytest.mark.req("REQ-11")
def test_pending_rows_without_any_balance_pass_by_the_booked_chain_as_before():
    rows = [KIOSK.replace("9926,5", ""), BAGERI.replace("9955", ""), *BOOKED]

    assert outcome("hb.csv", _text(rows)) == ("ok", [])


@pytest.mark.req("REQ-11")
def test_the_detail_counts_every_pending_row_when_one_fails():
    result = parse("hb.csv", _text([KIOSK.replace("9926,5", "9926,4"), BAGERI, *BOOKED]))

    detail = next(g.detail for g in result.metadata.quality.gates if g.name == "rows_left_out")
    assert detail == "2 row(s) with an amount and no date: page 1 row 2, page 1 row 3"


@pytest.mark.req("REQ-11")
def test_another_undated_row_still_fails_beside_proven_pending_rows():
    rows = [KIOSK, BAGERI, ";;Ranta;-5;9995", *BOOKED]

    result = parse("hb.csv", _text(rows))
    detail = next(g.detail for g in result.metadata.quality.gates if g.name == "rows_left_out")
    assert detail.startswith("1 row(s) with an amount and no date")


@pytest.mark.req("REQ-11")
@pytest.mark.parametrize(("model_pages", "fails"), [(frozenset({1}), True), (frozenset({2}), False)])
def test_pending_rows_the_model_read_prove_nothing(model_pages: frozenset[int], fails: bool):
    lines: list[str] = [HEAD, KIOSK, BAGERI, *BOOKED]
    header, *cells = [line.split(";") for line in lines]
    mapping = alias_mapping(header)
    assert mapping is not None
    table = SourceTable(page=1, index=1, header=header, rows=cells)
    run = apply_recipe([table], recipe_from_mapping(mapping, "csv", origin="alias"))
    assert run is not None

    failed = [g.name for g in evaluate(run.normalised, model_pages=model_pages) if not g.passed]
    assert failed == (["rows_left_out"] if fails else [])
