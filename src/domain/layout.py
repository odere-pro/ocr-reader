"""Find the transaction table inside a raw grid (spreadsheet sheet, CSV, fixed-width text). Pure."""

from __future__ import annotations

import re
from dataclasses import dataclass

from domain.mapping import alias_mapping
from domain.values import parse_amount, parse_date

_NUMBER_RE = re.compile(r"^[\s(+\-−]*[$€£]?\s*\d[\d\s.,']*\)?\s*-?[A-Za-z]{0,3}\.?$")  # noqa: RUF001  intentional: Unicode minus/dash/space variants are parsed on purpose
SCAN_ROWS = 60


@dataclass
class GridTable:
    header_row: int  # 0-based index into the grid
    header: list[str]
    rows: list[list[str]]
    preamble: list[str]  # text lines above the header (account info, bank name, period)
    row_numbers: list[int]  # 1-based grid row number of each entry in rows


def _is_number(cell: str) -> bool:
    return bool(cell) and bool(_NUMBER_RE.match(cell)) and parse_amount(cell, ",") is not None


def _is_date(cell: str) -> bool:
    return bool(cell) and any(ch.isdigit() for ch in cell) and parse_date(cell) is not None


def looks_like_data(row: list[str]) -> bool:
    cells = [c.strip() for c in row]
    return any(_is_date(c) for c in cells) and any(_is_number(c) for c in cells if not _is_date(c))


class _Cells:
    """Memoised cell and row tests for one grid: each cell is parsed at most once (date parsing is the slow part)."""

    def __init__(self, grid: list[list[str]]) -> None:
        self.grid = grid
        self.dates: dict[str, bool] = {}
        self.numbers: dict[str, bool] = {}
        self.data_rows: dict[int, bool] = {}

    def date(self, cell: str) -> bool:
        if cell not in self.dates:
            self.dates[cell] = _is_date(cell)
        return self.dates[cell]

    def number(self, cell: str) -> bool:
        if cell not in self.numbers:
            self.numbers[cell] = _is_number(cell)
        return self.numbers[cell]

    def is_data(self, n: int) -> bool:  # ``looks_like_data`` with the memos, same short-circuit order
        if n not in self.data_rows:
            row = self.grid[n]
            self.data_rows[n] = any(self.date(c) for c in row) and any(self.number(c) for c in row if not self.date(c))
        return self.data_rows[n]


def _candidates(grid: list[list[str]]) -> list[tuple[int, int]]:
    """(score without the alias bonus, index) of rows with 2+ labels followed by data rows."""
    cells = _Cells(grid)
    candidates: list[tuple[int, int]] = []
    for i, row in enumerate(grid[:SCAN_ROWS]):
        labels = sum(bool(c) and not cells.number(c) and not cells.date(c) for c in row)
        if labels < 2:
            continue
        data = sum(cells.is_data(n) for n in range(i + 1, min(i + 6, len(grid))) if any(grid[n]))
        if data:
            candidates.append((data * 10 + labels, i))
    return candidates


def _best_header(grid: list[list[str]], candidates: list[tuple[int, int]]) -> int | None:
    """Score = base + 100 for a known (alias) header; highest wins, ties go to the first row. Visit rows by base score
    and stop once even the alias bonus cannot beat the best, so the costly alias check runs on few rows."""
    best: tuple[int, int] | None = None  # (score, index)
    for base, i in sorted(candidates, key=lambda c: (-c[0], c[1])):
        if best is not None and base + 100 < best[0]:
            break
        score = base + (100 if alias_mapping(grid[i]) else 0)
        if best is None or score > best[0] or (score == best[0] and i < best[1]):
            best = (score, i)
    return None if best is None else best[1]


def find_table(grid: list[list[str]]) -> GridTable | None:
    """Header = the row of labels that is followed by data rows (a date and a number); known bank headers win."""
    grid = [[(c or "").strip() for c in row] for row in grid]
    i = _best_header(grid, _candidates(grid))
    if i is None:
        return None
    header = grid[i]
    width = max(len(header), *(len(r) for r in grid[i + 1 :])) if len(grid) > i + 1 else len(header)
    header = header + [""] * (width - len(header))
    kept = [(n, r) for n, r in enumerate(grid[i + 1 :], start=i + 2) if any(c for c in r)]
    rows = [r + [""] * (width - len(r)) for _, r in kept]
    preamble = [" ".join(c for c in r if c) for r in grid[:i] if any(r)]
    return GridTable(header_row=i, header=header, rows=rows, preamble=preamble, row_numbers=[n for n, _ in kept])
