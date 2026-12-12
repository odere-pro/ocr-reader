"""Spreadsheets (xlsx/xlsm, xlsb, xls, ods) via python-calamine → grids of strings.
No formulas evaluated, no macros run.

The amount conversion drops binary float tails such as 199.90000000000003. Calamine sniffs the format itself.
"""

from __future__ import annotations

import io
from datetime import date, datetime, time
from decimal import Decimal

MAX_ROWS = 100_000
MAX_COLS = 200


def cell_text(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.date().isoformat() if value.time() == time(0) else value.isoformat(sep=" ")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        d = Decimal(repr(round(value, 6)))
        return "0" if d == 0 else f"{d.normalize():f}"
    return str(value).strip()


def _read(data: bytes) -> list[tuple[str, list[list[str]]]]:
    from python_calamine import CalamineWorkbook

    wb = CalamineWorkbook.from_filelike(io.BytesIO(data))
    out = []
    for name in wb.sheet_names:
        rows = wb.get_sheet_by_name(name).to_python(skip_empty_area=False, nrows=MAX_ROWS)
        grid = [[cell_text(v) for v in row[:MAX_COLS]] for row in rows]
        while grid and not any(grid[-1]):
            grid.pop()
        out.append((name, grid))
    return out


read_xlsx = read_xlsb = read_xls = read_ods = _read
