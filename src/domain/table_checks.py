"""Cheap checks that catch model mistakes without another LLM call."""

from __future__ import annotations

import re
from collections.abc import Sequence
from collections.abc import Set as AbstractSet

from domain.document import SourceTable
from domain.markdown_tables import Table

# A number with optional thousand groups (",", ".", space, NBSP, apostrophe) and decimals.
# The (?!\d) stops "2023 2022" from being read as one number.
_GROUPED = re.compile(r"\d+(?:[.,  ']\d{3}(?!\d))*(?:[.,]\d+)?")  # noqa: RUF001  intentional: Unicode minus/dash/space variants are parsed on purpose
_PLAIN = re.compile(r"\d+(?:[.,]\d+)*")
MAX_LISTED = 10

Cell = tuple[int, int, int]  # (table index, data row offset from 0, column)


def number_digits(token: str) -> str:
    return re.sub(r"\D", "", token)


def text_numbers(text: str) -> set[str]:
    """All numbers in the text layer, compared by their digits only."""
    return {number_digits(m.group()) for rx in (_GROUPED, _PLAIN) for m in rx.finditer(text)}


def has_unknown_number(cell: str, known: AbstractSet[str]) -> bool:
    return any(number_digits(m.group()) not in known for m in _GROUPED.finditer(cell))


def check_numbers(
    tables: Sequence[Table | SourceTable], text_layer: str, exempt: AbstractSet[Cell] = frozenset()
) -> list[str]:
    """``exempt``: cells another check has proven (``chain_proof``), not compared with the text layer."""
    known = text_numbers(text_layer)
    warnings = []
    for table in tables:
        missing = [
            cell
            for offset, row in enumerate([table.header, *table.rows], start=-1)  # -1: the header
            for column, cell in enumerate(row)
            if (table.index, offset, column) not in exempt and has_unknown_number(cell, known)
        ]
        if missing:
            listed = ", ".join(repr(c) for c in missing[:MAX_LISTED])
            more = f" (+{len(missing) - MAX_LISTED} more)" if len(missing) > MAX_LISTED else ""
            warnings.append(
                f"table {table.index}: {len(missing)} cell(s) with numbers not in the PDF text layer: {listed}{more}"
            )
    return warnings


def check_shape(tables: list[Table]) -> list[str]:
    warnings = []
    for table in tables:
        if not table.rows:
            warnings.append(f"table {table.index}: header only, no data rows")
        if table.ragged_rows:
            rows = ", ".join(map(str, table.ragged_rows[:MAX_LISTED]))
            warnings.append(
                f"table {table.index}: row(s) {rows} have a different cell count than the header "
                f"({len(table.header)} columns) - check for shifted values"
            )
    return warnings


def validate_page(tables: list[Table], text_layer: str | None) -> list[str]:
    warnings = check_shape(tables)
    if text_layer:
        warnings += check_numbers(tables, text_layer)
    return warnings
