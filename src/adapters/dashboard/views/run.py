from __future__ import annotations

import sqlite3
from typing import Any

from adapters.dashboard.views.cells import table
from adapters.dashboard.views.events import log_event, model_calls, pretty
from adapters.dashboard.views.jobs import jobs
from adapters.dashboard.views.listings import logs_link
from adapters.telemetry.event_log import EventFilter, event_page
from adapters.telemetry.queries import MAX_ROWS

FACTS = ("filename", "status", "error_code", "bank", "rows", "straight_through", "accuracy", "total_s")
PAGES = (
    "SELECT page, method, model, seconds, attempts, tables, rows, warnings FROM pages WHERE run_id = ? ORDER BY page"
)


class UnknownRun(LookupError):
    pass


def run(conn: sqlite3.Connection, csrf: str, run_id: str) -> dict[str, Any]:
    if not run_id:
        raise UnknownRun
    found = conn.execute("SELECT * FROM runs WHERE run_id = ?", (run_id,)).fetchone()
    events = event_page(conn, EventFilter(run=run_id), size=MAX_ROWS).rows[::-1]
    if found is None and not events:
        raise UnknownRun
    return {
        "csrf": csrf,
        "run_id": run_id,
        "finished": found is not None,
        "jobs": jobs(conn, run_id) if found is None else [],
        "facts": table([] if found is None else [{name: found[name] for name in FACTS}]),
        "pages": table(conn.execute(PAGES, (run_id,)).fetchall()),
        "calls": table(model_calls(events)),
        "events": [log_event(row) for row in events],
        "logs": logs_link(run_id),
        "metadata": "" if found is None else pretty(found["metadata_json"]),
    }
