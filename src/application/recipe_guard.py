"""Deterministic checks on a model-drafted recipe against the sample table it was drafted from."""

from __future__ import annotations

from domain.document import SourceTable
from domain.recipe import Recipe, to_mapping
from domain.values import parse_amount

# Fields that cannot be fed from a column with no content in the sample.
NEEDS_CONTENT = ("booking_date", "debit", "credit")
NUMERIC = ("amount", "debit", "credit")


def guard_recipe(recipe: Recipe | None, tables: list[SourceTable]) -> tuple[Recipe | None, list[str]]:
    """Return the recipe with constant `extra` columns (the same label in every row, e.g. a button) downgraded to
    `ignore`, plus problems for booking_date/debit/credit mapped to an empty column."""
    if recipe is None:
        return None, []
    date_sources = {c.source for c in recipe.columns if c.field == "booking_date"}
    rows_by_source: dict[str, list[str]] = {}
    for t in tables:
        m = to_mapping(recipe, t.header)
        if m is None:
            continue
        date_idx = [i for i, label in enumerate(t.header) if label in date_sources]
        # Footer/summary rows (no booking date) must not count: they blank out label columns.
        dated = [r for r in t.rows if any(i < len(r) and r[i].strip() for i in date_idx)]
        rows = dated or t.rows  # no dates at all (empty date column): judge on every row
        for i, label in enumerate(t.header):
            rows_by_source.setdefault(label, []).extend(r[i].strip() if i < len(r) else "" for r in rows)
    problems: list[str] = []
    columns = []
    for col in recipe.columns:
        cells = rows_by_source.get(col.source, [])
        filled = [c for c in cells if c]
        if col.field in NEEDS_CONTENT and cells and not filled:
            problems.append(f"{col.field} is mapped to the empty column {col.source!r}; pick a column that has values")
        elif col.field in NUMERIC and filled and not any(parse_amount(c, recipe.decimal_mark or ".") for c in filled):
            problems.append(
                f"{col.field} is mapped to column {col.source!r} which has no numeric values "
                f"(e.g. {filled[0]!r}); pick the column holding the number, or use extra/ignore for text"
            )
        if col.field == "extra" and len(filled) >= 2 and len(set(filled)) == 1 and len(filled) == len(cells):
            col = col.model_copy(update={"field": "ignore"})
        columns.append(col)
    return recipe.model_copy(update={"columns": columns}), problems
