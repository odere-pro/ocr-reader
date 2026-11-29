"""Read-side helpers over the run store: KPI summary with the percentiles SQLite can't compute."""

from __future__ import annotations

import contextlib
import sqlite3
import time
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any

MAX_ROWS = 500
QUERY_SECONDS = 3.0
_ALLOWED = ("select", "with", "values", "explain")


PAGE_SIZES = (25, 50, 100, 200)
DEFAULT_PAGE_SIZE = 50
MAX_FILTER_CHARS = 200


@contextlib.contextmanager
def time_limit(conn: sqlite3.Connection, seconds: float = QUERY_SECONDS) -> Iterator[None]:
    """Stop any query of ``conn`` after ``seconds``: it raises ``sqlite3.OperationalError``."""
    deadline = time.monotonic() + seconds
    conn.set_progress_handler(lambda: int(time.monotonic() > deadline), 10_000)
    try:
        yield
    finally:
        conn.set_progress_handler(None, 0)


def like(text: str) -> str:
    """``text`` as a literal inside ``LIKE ? ESCAPE '!'``."""
    return text.replace("!", "!!").replace("%", "!%").replace("_", "!_")


def day_or_time(text: str) -> str:
    """A day or a time as the start of a stored UTC time stamp. ``ValueError`` when it is neither."""
    moment = datetime.fromisoformat(text)
    if moment.tzinfo is not None:
        moment = moment.astimezone(UTC).replace(tzinfo=None)
    if ":" not in text:
        return moment.date().isoformat()
    return moment.isoformat(timespec="seconds" if moment.second else "minutes")


def page_size(text: str | None) -> int:
    return next((size for size in PAGE_SIZES if str(size) == text), DEFAULT_PAGE_SIZE)


def read_only_query(
    conn: sqlite3.Connection, sql: str, args: dict[str, Any] | None = None
) -> tuple[list[str], list[tuple]]:
    """Run one SELECT/WITH/VALUES/EXPLAIN query: ``QUERY_SECONDS`` timeout, ``MAX_ROWS`` cap.

    Raises ``ValueError`` for other statements and ``sqlite3.Error`` for bad SQL.
    """
    if not sql.lstrip().lower().startswith(_ALLOWED):
        raise ValueError("Only SELECT / WITH queries are allowed.")
    with time_limit(conn):
        cur = conn.execute(sql, args or {})
        rows = cur.fetchmany(MAX_ROWS)
        cols = [d[0] for d in cur.description or []]
    return cols, [tuple(r) for r in rows]


def percentile(values: list[float], p: float) -> float | None:
    if not values:
        return None
    s = sorted(values)
    k = (len(s) - 1) * p
    lo, hi = int(k), min(int(k) + 1, len(s) - 1)
    return round(s[lo] + (s[hi] - s[lo]) * (k - lo), 3)


def summary(conn: sqlite3.Connection) -> dict[str, Any]:
    """KPI view plus percentiles SQLite can't compute."""
    kpi = dict(conn.execute("SELECT * FROM v_kpi").fetchone() or {})
    times = [r[0] for r in conn.execute("SELECT total_s FROM runs WHERE total_s IS NOT NULL")]
    kpi["p50_job_seconds"] = percentile(times, 0.5)
    kpi["p95_job_seconds"] = percentile(times, 0.95)
    return kpi
