from __future__ import annotations

import sqlite3
from datetime import UTC, datetime
from typing import Any

from adapters.dashboard import metrics
from adapters.dashboard.views.cells import number, table
from adapters.dashboard.views.jobs import jobs
from adapters.telemetry.queries import MAX_ROWS
from adapters.telemetry.sqlite import summary

STALE_S = 120
DAYS_SHOWN = 14
RECENT_SHOWN = 10
NEWEST_DAYS = "SELECT * FROM v_daily ORDER BY day DESC LIMIT ?"
RECENT = (
    "SELECT run_id, created, status, error_code, filename, file_type, bank, rows, "
    "balance_pass_rate, straight_through, accuracy, total_s FROM runs ORDER BY created DESC LIMIT ?"
)


def overview(conn: sqlite3.Connection, csrf: str) -> dict[str, Any]:
    days = conn.execute(NEWEST_DAYS, (DAYS_SHOWN,)).fetchall()
    return {
        "csrf": csrf,
        "tiles": _tiles(metrics.OVERVIEW, summary(conn)),
        "jobs": jobs(conn),
        "days": [
            {"day": d["day"], "jobs": d["jobs"], "straight_through_rate": number(d["straight_through_rate"])}
            for d in reversed(days)
        ],
        "services": table(_services(conn)),
        "recent": table(conn.execute(RECENT, (RECENT_SHOWN,)).fetchall()),
    }


def metric_tables(conn: sqlite3.Connection) -> dict[str, Any]:
    kpi = summary(conn)
    tables = [(card.title, card.tip, conn.execute(card.sql).fetchall()) for card in metrics.CARDS]
    tables.append(("Daily results", metrics.DAILY_TIP, conn.execute(NEWEST_DAYS, (MAX_ROWS,)).fetchall()))
    return {
        "groups": [{"name": g.name, "help": g.tip, "tiles": _tiles(g.keys, kpi)} for g in metrics.GROUPS],
        "tables": [{"title": title, "help": tip, "table": table(rows)} for title, tip, rows in tables],
    }


def _tiles(keys: tuple[str, ...], kpi: dict[str, Any]) -> list[dict[str, str]]:
    chosen = (metrics.BY_KEY[key] for key in keys)
    return [{"name": tile.label, "value": tile.value(kpi), "detail": tile.tip} for tile in chosen]


def _services(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    now = datetime.now(UTC)
    return [
        {
            "service": r["name"],
            "health": "ok"
            if r["ok"] and (now - datetime.fromisoformat(r["seen"])).total_seconds() < STALE_S
            else "failed",
            "seen": r["seen"],
            "detail": r["detail"],
        }
        for r in conn.execute("SELECT name, seen, ok, detail FROM services ORDER BY name")
    ]
