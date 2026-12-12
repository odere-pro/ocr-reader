"""Deterministic checks on a model-drafted recipe against the sample table (no model needed)."""

from __future__ import annotations

import pytest

from application.recipe_guard import guard_recipe
from domain.document import SourceTable
from domain.recipe import Fingerprint, Recipe, RecipeColumn

HEADER = ["Datum", "Text", "Belopp", "Kvitto", "Tom"]


def _recipe(fields: list[str]) -> Recipe:
    return Recipe(
        id="guard-test",
        fingerprint=Fingerprint(kind="csv", header=HEADER),
        columns=[RecipeColumn(source=s, field=f) for s, f in zip(HEADER, fields, strict=True)],
    )


def _table(rows: list[list[str]]) -> SourceTable:
    return SourceTable(page=1, index=1, header=HEADER, rows=rows)


ROWS = [
    ["2026-10-01", "ICA", "-12,50", "Receipt", ""],
    ["2026-10-02", "LON", "100,00", "Receipt", ""],
]


@pytest.mark.req("REQ-07")
def test_booking_date_on_an_empty_column_is_rejected():
    _, problems = guard_recipe(
        _recipe(["value_date", "description", "amount", "extra", "booking_date"]), [_table(ROWS)]
    )
    assert any("booking_date" in p and "empty" in p for p in problems)


@pytest.mark.req("REQ-07")
def test_debit_or_credit_on_an_all_empty_column_is_rejected():
    _, problems = guard_recipe(_recipe(["booking_date", "description", "debit", "extra", "credit"]), [_table(ROWS)])
    assert any("credit" in p and "empty" in p for p in problems)
    assert not any("debit" in p for p in problems)


@pytest.mark.req("REQ-07")
def test_constant_ui_label_extra_is_downgraded_to_ignore():
    fixed, problems = guard_recipe(
        _recipe(["booking_date", "description", "amount", "extra", "ignore"]), [_table(ROWS)]
    )
    assert problems == []
    assert fixed is not None
    assert [c.field for c in fixed.columns] == ["booking_date", "description", "amount", "ignore", "ignore"]


@pytest.mark.req("REQ-07")
def test_varying_extra_and_single_row_tables_are_kept():
    rows = [["2026-10-01", "ICA", "-12,50", "A", ""], ["2026-10-02", "LON", "100,00", "B", ""]]
    fixed, problems = guard_recipe(
        _recipe(["booking_date", "description", "amount", "extra", "ignore"]), [_table(rows)]
    )
    assert problems == []
    assert fixed is not None
    assert fixed.columns[3].field == "extra"
    one, _ = guard_recipe(_recipe(["booking_date", "description", "amount", "extra", "ignore"]), [_table(ROWS[:1])])
    assert one is not None
    assert one.columns[3].field == "extra"


@pytest.mark.req("REQ-07")
def test_footer_row_does_not_keep_a_constant_label_column_as_extra():
    """Footer has no booking date and no label."""
    rows = [*ROWS, ["", "Summa", "87,50", "", ""]]
    rows[0][3] = rows[1][3] = "[+]"
    fixed, _ = guard_recipe(_recipe(["booking_date", "description", "amount", "extra", "ignore"]), [_table(rows)])
    assert fixed is not None
    assert fixed.columns[3].field == "ignore"


@pytest.mark.req("REQ-07")
def test_text_column_mapped_to_amount_debit_or_credit_is_rejected():
    """Text column holds words."""
    for field in ("amount", "debit", "credit"):
        fields = ["booking_date", field, "ignore", "description", "ignore"]
        _, problems = guard_recipe(_recipe(fields), [_table(ROWS)])
        assert any(field in p and "no numeric" in p for p in problems), field


@pytest.mark.req("REQ-07")
def test_numeric_amount_column_is_accepted_and_empty_debit_is_not_double_flagged():
    _, problems = guard_recipe(_recipe(["booking_date", "description", "amount", "ignore", "ignore"]), [_table(ROWS)])
    assert problems == []
    _, problems = guard_recipe(_recipe(["booking_date", "description", "ignore", "ignore", "debit"]), [_table(ROWS)])
    assert len(problems) == 1
    assert "empty" in problems[0]
