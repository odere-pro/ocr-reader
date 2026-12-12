"""Rows of the source that no transaction came from: money left out without proof must fail a gate, never end ok."""

from typing import Any

import pytest

from adapters.banks.toml_registry import TomlBankRegistry
from adapters.readers import FileReader
from adapters.recipes import MemoryRecipeStore
from adapters.store.memory import MemoryArtifactStore
from application.pipeline import ParseStatementService
from application.ports import ParseRequest
from application.settings import EngineSettings

HEADER = "Date;Description;Amount\n"
BALANCES = "Date;Description;Amount;Balance\n"


class _NoEvents:
    def emit(self, *_: Any, **__: Any) -> None: ...


def parse(name: str, text: str):
    service = ParseStatementService(
        reader=FileReader(dpi=72), store=MemoryArtifactStore(), banks=TomlBankRegistry(), ocr=None, llm=None,
        recipes=MemoryRecipeStore(), events=_NoEvents(), settings=EngineSettings(model="none"),
    )  # fmt: skip
    return service.parse(ParseRequest(data=text.encode(), filename=name))


def outcome(name: str, text: str) -> tuple[str, list[str]]:
    result = parse(name, text)
    return result.metadata.status, [g.name for g in result.metadata.quality.gates if not g.passed]


@pytest.mark.req("REQ-11")
@pytest.mark.parametrize("undated", ["", "-", "?"], ids=["blank", "dash", "mark"])
def test_an_undated_row_with_an_amount_fails(undated):
    text = f"{HEADER}2024-01-01;A;-10,00\n{undated};B;-20,00\n2024-01-02;C;5,00\n"
    assert outcome("a.csv", text) == ("needs_review", ["rows_left_out"])


@pytest.mark.req("REQ-11")
def test_the_detail_counts_rows_and_names_no_content():
    result = parse("a.csv", f"{HEADER}2024-01-01;A;-10,00\n;Secret shop;-20,00\n2024-01-02;C;5,00\n")
    detail = next(g.detail for g in result.metadata.quality.gates if g.name == "rows_left_out")
    assert detail == "1 row(s) with an amount and no date: page 1 row 3"


@pytest.mark.req("REQ-11")
def test_an_undated_row_in_debit_and_credit_columns_fails():
    text = "Date;Description;Debit;Credit\n2024-01-01;A;10,00;\n;B;20,00;\n2024-01-02;C;;5,00\n"
    assert outcome("a.csv", text) == ("needs_review", ["rows_left_out"])


@pytest.mark.req("REQ-11")
def test_an_undated_last_row_with_its_own_balance_fails_though_the_chain_holds():
    text = f"{BALANCES}2024-01-01;A;-10,00;90,00\n2024-01-02;C;5,00;95,00\n;B;-20,00;75,00\n"
    assert outcome("a.csv", text) == ("needs_review", ["rows_left_out"])


@pytest.mark.req("REQ-11")
@pytest.mark.parametrize(
    "line",
    [
        ";Summa januari;-5,00",
        ";Total;-5,00",
        ";Delsumma;-5,00",
        ";Totalt;-5,00",
        ";Sum;99,00",
        ";;-5,00",
        "Total;;-5,00",
    ],
)
def test_a_total_line_is_not_a_left_out_row(line):
    assert outcome("a.csv", f"{HEADER}2024-01-01;A;-10,00\n2024-01-02;C;5,00\n{line}\n") == ("ok", [])


@pytest.mark.req("REQ-11")
def test_a_label_that_only_holds_a_total_word_inside_another_is_no_total():
    text = f"{HEADER}2024-01-01;A;-10,00\n;Totalenergies fuel;-20,00\n2024-01-02;C;5,00\n"
    assert outcome("a.csv", text) == ("needs_review", ["rows_left_out"])


@pytest.mark.req("REQ-11")
def test_printed_opening_and_closing_prove_an_undated_line_is_no_transaction():
    rows = "2024-01-01;A;-10,00\n;Rate note;1,50\n2024-01-02;C;5,00\n"
    text = f"{HEADER};Opening balance;100,00\n{rows};Closing balance;95,00\n"
    assert outcome("a.csv", text) == ("ok", [])


@pytest.mark.req("REQ-11")
def test_a_balance_chain_proves_an_undated_line_without_a_balance_is_no_transaction():
    text = f"{BALANCES}2024-01-01;A;-10,00;90,00\n;Rate note;1,50;\n2024-01-02;C;5,00;95,00\n"
    assert outcome("a.csv", text) == ("ok", [])


def _table(*rows: tuple[str, ...]) -> str:
    return "<table>" + "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows) + "</table>"


def _html(*tables: str) -> str:
    return f"<html><body>{''.join(tables)}</body></html>"


CREDITS = _table(("Date", "Description", "Credit"), ("2024-01-01", "A", "10.50"), ("2024-01-03", "B", "10.50"),
                 ("2024-01-03", "C", "11.50"))  # fmt: skip
CHAINED = _table(("Date", "Description", "Amount", "Balance"), ("2024-01-01", "A", "-10.50", "89.50"),
                 ("2024-01-02", "B", "20.00", "109.50"), ("2024-01-03", "C", "-9.50", "100.00"))  # fmt: skip


@pytest.mark.req("REQ-11")
def test_a_table_the_recipe_cannot_map_fails_when_it_holds_dated_money():
    other = _table(("Date", "Description", "Withdrawals made"), ("2024-01-02", "B", "99.50"))
    assert outcome("a.xls", _html(CREDITS, other)) == ("needs_review", ["rows_left_out"])


@pytest.mark.req("REQ-11")
def test_an_unmapped_table_of_the_same_width_fails_though_the_chain_holds():
    other = _table(("Date", "Description", "Sum total", "Left"), ("2024-01-04", "D", "-50.00", "50.00"))
    assert outcome("a.xls", _html(CHAINED, other)) == ("needs_review", ["rows_left_out"])


@pytest.mark.req("REQ-11")
def test_a_chain_proves_a_side_table_of_another_width_is_no_transaction_table():
    side = _table(("Valid from", "Rate"), ("2024-01-01", "3.50"), ("2024-02-01", "3.75"))
    assert outcome("a.xls", _html(CHAINED, side)) == ("ok", [])


@pytest.mark.req("REQ-11")
def test_an_unmapped_table_without_dated_money_is_ignored():
    side = _table(("Name", "Address"), ("Anna", "Street 1"), ("Bo", "Street 2"))
    assert outcome("a.xls", _html(CREDITS, side)) == ("ok", [])
