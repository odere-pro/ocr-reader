from __future__ import annotations

import sqlite3
from collections.abc import Callable
from typing import Any
from urllib.parse import quote

from adapters.dashboard.views.cells import grid
from adapters.telemetry.insights import GROUPS, INSIGHTS
from adapters.telemetry.queries import MAX_ROWS, read_only_query

DEFAULT_QUERY = "SELECT * FROM v_kpi"
TABLES = ("runs", "pages", "events", "services")
VIEWS = (
    *("v_kpi", "v_daily", "v_input_mix", "v_recipe_methods", "v_recipes", "v_banks", "v_errors", "v_models"),
    *("v_model_calls", "v_interfaces"),
)
EXAMPLES = {
    "North star by week": "SELECT strftime('%Y-W%W', created) AS week, COUNT(*) AS jobs,\n"
    "       ROUND(AVG(straight_through), 3) AS straight_through_rate\nFROM runs GROUP BY week ORDER BY week",
    "Why not straight-through": "SELECT run_id, filename, status, error_code, bank, data_verified, bank_known,"
    " review_reasons\n"
    "FROM runs WHERE straight_through = 0 ORDER BY created DESC LIMIT 50",
    "Slowest runs": "SELECT run_id, filename, file_type, pages, total_s,\n"
    "       ROUND(total_s / MAX(pages, 1), 1) AS s_per_page\nFROM runs ORDER BY total_s DESC LIMIT 20",
    "Model speed": "SELECT * FROM v_models",
    "Accuracy (scored runs)": "SELECT filename, model, recipe_method, accuracy, balance_pass_rate, total_s\n"
    "FROM runs WHERE accuracy IS NOT NULL ORDER BY created DESC",
    "Agent actions": "SELECT r.filename, j.value ->> '$.step' AS step, j.value ->> '$.outcome' AS outcome\n"
    "FROM runs r, json_each(r.metadata_json, '$.agent_actions') j ORDER BY r.created DESC LIMIT 100",
}


def sql(connect: Callable[[], sqlite3.Connection], query: str | None) -> dict[str, Any]:
    return {
        "query": query or DEFAULT_QUERY,
        "tables": list(TABLES),
        "views": list(VIEWS),
        "examples": [_ready(name, text) for name, text in EXAMPLES.items()],
        "insights": [
            {"group": group, "questions": [_ready(i.question, i.text()) for i in INSIGHTS if i.group == group]}
            for group in GROUPS
        ],
        **_answer(connect, query),
    }


def _ready(label: str, query: str) -> dict[str, str]:
    return {"label": label, "href": f"/sql?q={quote(query)}"}


def _answer(connect: Callable[[], sqlite3.Connection], query: str | None) -> dict[str, Any]:
    if not query:
        return {"error": None, "note": "", "table": None}
    try:
        with connect() as conn:
            names, rows = read_only_query(conn, query)
    except (ValueError, sqlite3.Error) as exc:
        return {"error": str(exc), "note": "", "table": None}
    note = f"{len(rows)} row(s){' (limit reached)' if len(rows) == MAX_ROWS else ''}"
    return {"error": None, "note": note, "table": grid(names, rows)}
