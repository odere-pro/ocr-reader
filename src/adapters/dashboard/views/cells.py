from __future__ import annotations

import json
import math
import sqlite3
from collections.abc import Iterable, Sequence
from typing import Any

from adapters.dashboard.tips import COLUMNS

MAX_SAFE_INTEGER = 2**53 - 1
NOTHING = "\N{EN DASH}"
Table = dict[str, Any]


def to_json(data: Any) -> bytes:
    return json.dumps(data, allow_nan=False).encode()


def cell(value: Any) -> str | int | float | bool | None:
    if value is None or isinstance(value, str | bool):
        return value
    if isinstance(value, int) and abs(value) <= MAX_SAFE_INTEGER:
        return value
    if isinstance(value, float) and math.isfinite(value):
        return value
    return str(value)


def number(value: Any) -> int | float | None:
    shown = cell(value)
    return shown if isinstance(shown, int | float) and not isinstance(shown, bool) else None


def grid(names: Sequence[str], rows: Iterable[Iterable[Any]]) -> Table:
    return {
        "columns": [{"name": name, "help": COLUMNS.get(name, "")} for name in names],
        "rows": [[cell(value) for value in row] for row in rows],
    }


def table(rows: Sequence[sqlite3.Row] | Sequence[dict[str, Any]]) -> Table:
    if not rows:
        return grid([], [])
    names = list(rows[0].keys())
    return grid(names, ([row[name] for name in names] for row in rows))


def fmt(value: Any) -> str:
    if value is None:
        return NOTHING
    if isinstance(value, float):
        return f"{value:,.4g}" if abs(value) < 1 else f"{value:,.2f}"
    return str(value)


def pct(value: Any) -> str:
    return NOTHING if value is None else f"{100 * float(value):.1f}%"
