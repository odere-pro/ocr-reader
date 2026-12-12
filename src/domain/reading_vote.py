"""Per-cell vote over a page's readings.

The photo and scan misreads are single readings at a decision boundary: the same pixels read at another scale give
other errors ("CIRCLE" in one reading, "BÖKHANDELN" in another). The page's text cells are voted over its readings
(the full-page reading, the zoomed bands, a retry and, on a tie, a native or rescaled reading); the reported value is
the strict majority. A tie keeps the full-page reading's value.

A vote never clears a page: every cell the readings disagree on is listed (``Vote.disagreements``), and
``ocr_cross_read`` fails on any of them. Money and the booking date are not voted: they align the rows (as in
``gates.zoom_diffs``) and the balance chain checks the money. Cells are compared after whitespace is collapsed only;
no spelling is corrected.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace

from domain.document import SourceTable

_DATE = re.compile(r"\d{2,4}[-./]\d{1,2}[-./]\d{1,4}")
_AMOUNT = re.compile(r"[-−+]?\d[\d.,']*[.,]\d{2}")  # noqa: RUF001  intentional: the Unicode minus is a sign
_FLAG_MAX = 2
"""A column whose cells are all this short, such as D/C or +/-, is a sign column. The vote skips it."""


def _text(cell: str) -> str:
    return " ".join(cell.split())


def _money(cell: str) -> str:
    return "".join(cell.split())


@dataclass(frozen=True)
class _Roles:
    date: int | None
    """The first date column, the booking date. It aligns rows and takes no vote."""
    money: frozenset[int]
    """Amount, balance and sign columns. They align rows and take no vote."""

    def voted(self, width: int) -> list[int]:
        return [c for c in range(width) if c != self.date and c not in self.money]


def _share(cells: list[str], test: re.Pattern[str]) -> bool:
    filled = [c for c in cells if c]
    return bool(filled) and 2 * sum(bool(test.fullmatch(c)) for c in filled) >= len(filled)


def _roles(table: SourceTable) -> _Roles:
    width = len(table.header)
    cols = [[_money(r[c]) if c < len(r) else "" for r in table.rows] for c in range(width)]
    dates = [c for c in range(width) if _share(cols[c], _DATE)]
    money = {c for c in range(width) if c not in dates and _share(cols[c], _AMOUNT)}
    money |= {c for c in range(width) if any(cols[c]) and all(len(v) <= _FLAG_MAX for v in cols[c])}
    return _Roles(dates[0] if dates else None, frozenset(money))


def _key(row: list[str], roles: _Roles) -> tuple[str, tuple[str, ...]]:
    date = _money(row[roles.date]) if roles.date is not None and roles.date < len(row) else ""
    return date, tuple(_money(row[c]) if c < len(row) else "" for c in sorted(roles.money))


def _cell(row: list[str], c: int) -> str:
    return _text(row[c]) if c < len(row) else ""


@dataclass
class _Reading:
    """Another reading's rows of the table's width, each aligned to at most one row of the first reading."""

    name: str
    rows: list[list[str]]
    used: set[int]

    def partner(self, row: list[str], roles: _Roles) -> list[str] | None:
        """The unused row with ``row``'s key (booking date and money); else the same booking date and one equal
        money cell, so a misread amount still aligns. Of several, the one with the fewest differing text cells."""
        free = [i for i in range(len(self.rows)) if i not in self.used]
        date, money = _key(row, roles)
        exact = [i for i in free if _key(self.rows[i], roles) == (date, money)]
        near = exact or [
            i
            for i in free
            if (k := _key(self.rows[i], roles))[0] == date
            and any(a == b != "" for a, b in zip(k[1], money, strict=True))
        ]
        if not near:
            return None
        cols = roles.voted(len(row))
        best = min(near, key=lambda i: sum(_cell(self.rows[i], c) != _cell(row, c) for c in cols))
        self.used.add(best)
        return self.rows[best]


@dataclass(frozen=True)
class Vote:
    tables: list[SourceTable]
    """The first reading, with each voted cell replaced by its strict majority."""
    disagreements: list[str]
    """Every cell that the readings did not agree on, with its tally and outcome."""
    tied: bool
    """True when some cell has no strict majority. A further reading may decide it."""


FIRST = "page"
"""The name of the full-page reading in the tallies."""


def _tally(values: list[tuple[str, str]]) -> tuple[str | None, str]:
    """(strict-majority value or None on a tie, the tally as text)."""
    counts = Counter(v for _, v in values)
    top, n = counts.most_common(1)[0]
    shown = ", ".join(f"{name} {value!r}" for name, value in values)
    return (top if 2 * n > len(values) else None), shown


def _vote_row(
    row: list[str], partners: list[tuple[str, list[str]]], roles: _Roles, where: str
) -> tuple[list[str], list[str], bool]:
    out, notes, tied = list(row), [], False
    for c in roles.voted(len(row)):
        values = [(FIRST, _cell(row, c)), *((name, _cell(r, c)) for name, r in partners)]
        if len({v for _, v in values}) == 1:
            continue
        winner, shown = _tally(values)
        tied = tied or winner is None
        if winner is not None and c < len(out) and winner != _text(out[c]):
            out[c] = winner
        notes.append(f"{where} column {c + 1}: {shown} → " + (repr(winner) if winner is not None else "tie, page kept"))
    return out, notes, tied


def _vote_table(table: SourceTable, others: list[_Reading]) -> tuple[SourceTable, list[str], bool]:
    roles = _roles(table)
    rows, notes, tied = [], [], False
    for i, row in enumerate(table.rows):
        if roles.date is None or not any(ch.isdigit() for ch in _key(row, roles)[0]):
            rows.append(row)
            continue
        partners = [(o.name, p) for o in others if (p := o.partner(row, roles)) is not None]
        voted, row_notes, row_tied = _vote_row(row, partners, roles, f"table {table.index} row {i + 1}")
        rows.append(voted)
        notes += row_notes
        tied = tied or row_tied
    return replace(table, rows=rows), notes, tied


def vote(first: list[SourceTable], others: Mapping[str, Sequence[SourceTable]]) -> Vote:
    """Vote each text cell of ``first`` (the full-page reading) over ``others`` (reading name → its tables, e.g. the
    zoomed bands' tables together). A row of another reading counts only where it aligns with a first-reading row of
    a table of the same width; a reading without the row abstains."""
    tables, notes, tied = [], [], False
    for table in first:
        width = len(table.header)
        readings = [
            _Reading(name, [r for t in ts if len(t.header) == width for r in t.rows], set())
            for name, ts in others.items()
        ]
        voted, table_notes, table_tied = _vote_table(table, readings)
        tables.append(voted)
        notes += table_notes
        tied = tied or table_tied
    return Vote(tables=tables, disagreements=notes, tied=tied)


def same_rows(a: Sequence[SourceTable], b: Sequence[SourceTable]) -> bool:
    """Two readings with the same cells (whitespace aside): a kept retry is the first reading, not a second one."""

    def cells(ts: Sequence[SourceTable]) -> list[list[str]]:
        return [[_text(c) for c in r] for t in ts for r in t.rows]

    return cells(a) == cells(b)
