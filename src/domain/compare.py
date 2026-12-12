"""Score an extracted CSV against a ground-truth CSV, cell by cell.

Rows are aligned with difflib, so a dropped or extra row only costs that row instead of
shifting every row after it.
"""

from __future__ import annotations

import csv
import difflib
import io
from dataclasses import dataclass, field

MAX_LISTED = 20


@dataclass
class CompareResult:
    columns: list[str]
    expected_rows: int
    actual_rows: int
    exact_rows: int = 0
    missing_rows: list[int] = field(default_factory=list)
    """1-based rows of expected that the actual file lacks."""
    extra_rows: list[int] = field(default_factory=list)
    """1-based rows of actual that expected lacks."""
    correct_cells: dict[str, int] = field(default_factory=dict)
    mismatches: list[str] = field(default_factory=list)

    @property
    def total_cells(self) -> int:
        return self.expected_rows * len(self.columns)

    @property
    def cell_accuracy(self) -> float:
        return sum(self.correct_cells.values()) / self.total_cells if self.total_cells else 1.0


def _parse(text: str, delimiter: str) -> tuple[list[str], list[list[str]]]:
    rows = list(csv.reader(io.StringIO(text.lstrip("\ufeff")), delimiter=delimiter))
    if not rows:
        return [], []
    return [h.strip() for h in rows[0]], rows[1:]


def compare_text(
    actual: str, expected: str, delimiter: str = ",", expected_delimiter: str | None = None
) -> CompareResult:
    return compare_grids(*_parse(actual, delimiter), *_parse(expected, expected_delimiter or delimiter))


def compare_grids(
    head_a: list[str], rows_a: list[list[str]], head_e: list[str], rows_e: list[list[str]]
) -> CompareResult:
    columns = [h for h in head_e if h in head_a]
    idx_a = [head_a.index(c) for c in columns]
    idx_e = [head_e.index(c) for c in columns]

    def project(rows: list[list[str]], idx: list[int]) -> list[tuple[str, ...]]:
        return [tuple(r[i].strip() if i < len(r) else "" for i in idx) for r in rows]

    ta, te = project(rows_a, idx_a), project(rows_e, idx_e)
    result = CompareResult(columns=columns, expected_rows=len(te), actual_rows=len(ta))
    result.correct_cells = {c: 0 for c in columns}
    if missing := [h for h in head_e if h not in head_a]:
        result.mismatches.append(f"columns missing from output: {', '.join(missing)}")

    matcher = difflib.SequenceMatcher(None, te, ta, autojunk=False)
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            result.exact_rows += i2 - i1
            for c in columns:
                result.correct_cells[c] += i2 - i1
            continue
        paired = min(i2 - i1, j2 - j1) if tag == "replace" else 0
        for k in range(paired):
            e_row, a_row = te[i1 + k], ta[j1 + k]
            diffs = []
            for c, ev, av in zip(columns, e_row, a_row, strict=True):
                if ev == av:
                    result.correct_cells[c] += 1
                else:
                    diffs.append(f"{c}: expected {ev!r}, got {av!r}")
            result.mismatches.append(f"row {i1 + k + 1}: " + "; ".join(diffs))
        result.missing_rows += list(range(i1 + paired + 1, i2 + 1))
        result.extra_rows += list(range(j1 + paired + 1, j2 + 1))
    return result
