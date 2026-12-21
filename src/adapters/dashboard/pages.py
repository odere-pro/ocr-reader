from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote

from adapters.dashboard import log_pages, metrics
from adapters.dashboard.actions import Actions
from adapters.dashboard.config_page import config_page
from adapters.dashboard.context import DashboardContext, listens
from adapters.dashboard.inspector_page import inspector_page
from adapters.dashboard.json_view import stored_json
from adapters.dashboard.markup import card, esc, page, table, tip, trend_svg
from adapters.dashboard.tips import KINDS
from adapters.telemetry.cancels import SqliteRunCancels
from adapters.telemetry.event_log import EventFilter, event_page
from adapters.telemetry.insights import GROUPS, INSIGHTS
from adapters.telemetry.progress import active_jobs
from adapters.telemetry.queries import MAX_ROWS, read_only_query
from adapters.telemetry.sqlite import open_read_only, summary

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

STALE_S = 120


def _tiles(kind: str, kpi: dict[str, Any]) -> str:
    tiles = "".join(
        f'<div class="tile {kind}">'
        + tip(f'<span class="v">{t.value(kpi)}</span><span class="k">{esc(t.label)}</span>', t.tip)
        + "</div>"
        for t in metrics.TILES
        if t.kind == kind
    )
    name = tip(esc(metrics.KIND_NAMES[kind]), KINDS[kind])
    return f'<h2 class="kind {kind}">{name}</h2><div class="tiles">{tiles}</div>'


class Dashboard:
    def __init__(
        self,
        db: Path,
        context: DashboardContext | None = None,
        *,
        connect: Callable[[], sqlite3.Connection] | None = None,
        cancel: Callable[[str], bool] | None = None,
    ) -> None:
        self.db, self.connect = db, connect
        self.context = context or DashboardContext()
        self.actions = Actions(self.context, cancel or SqliteRunCancels(db).request)

    def config(self) -> bytes:
        return config_page(self.context, self.actions.csrf, self.actions.last.get("/config"))

    def inspector(self) -> bytes:
        return inspector_page(self.context, self.actions.csrf, self.actions.last.get("/inspector"))

    def inspector_is_on(self) -> bool:
        if self.context.inspector is None:
            return listens(self.context.inspector_url)
        return self.context.inspector.state() == "on"

    def conn(self) -> sqlite3.Connection:
        if self.connect is not None:
            return self.connect()
        conn = open_read_only(self.db)

        def deny_attach(action: int, *_: Any) -> int:
            return (
                sqlite3.SQLITE_DENY if action in (sqlite3.SQLITE_ATTACH, sqlite3.SQLITE_DETACH) else sqlite3.SQLITE_OK
            )

        conn.set_authorizer(deny_attach)
        return conn

    def overview(self) -> bytes:
        with self.conn() as c:
            kpi = summary(c)
            days = c.execute("SELECT * FROM v_daily").fetchall()
            recent = c.execute(
                "SELECT run_id, created, status, error_code, filename, file_type, bank, rows, "
                "balance_pass_rate, straight_through, accuracy, total_s FROM runs ORDER BY created DESC LIMIT 15"
            ).fetchall()
            cards = "".join(
                card(m.title, table(c.execute(m.sql).fetchall()), kind=m.kind, help_text=m.tip) for m in metrics.CARDS
            )
            cards += card("Services", table(self._services(c)), kind="neutral", help_text=metrics.SERVICES_TIP)
            active = log_pages.progress_table(active_jobs(c), self.actions.csrf)
        groups = "".join(_tiles(kind, kpi) for kind in ("north", "input", "counter"))
        legend = "".join(
            tip(f'<i class="dot {kind}"></i>{esc(name)}', KINDS[kind]) for kind, name in metrics.KIND_NAMES.items()
        )
        body = (
            f'<p class="legend">{legend}</p>{groups}'
            + card("In progress", active, kind="neutral", help_text=metrics.PROGRESS_TIP)
            + card("Daily", trend_svg(days), help_text=metrics.DAILY_TIP)
            + f'<div class="grid">{cards}</div>'
            + card("Recent runs", table(recent, "run_id"), help_text=metrics.RECENT_TIP)
        )
        return page("ocr-reader dashboard", body)

    def _services(self, c: sqlite3.Connection) -> list[dict[str, Any]]:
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
            for r in c.execute("SELECT name, seen, ok, detail FROM services ORDER BY name")
        ]

    def logs(self, level: str | None = None, *, query: Mapping[str, str | None] | None = None) -> bytes:
        with self.conn() as c:
            return log_pages.logs_page(c, {"level": level, **(query or {})})

    def progress(self) -> bytes:
        with self.conn() as c:
            return log_pages.progress_page(c, self.actions.csrf, self.actions.last.get("/progress"))

    def progress_json(self) -> bytes:
        with self.conn() as c:
            return json.dumps({"jobs": [job.as_dict() for job in active_jobs(c)]}, indent=2).encode()

    def health(self) -> bytes:
        with self.conn() as c:
            c.execute("SELECT COUNT(*) FROM runs").fetchone()
        return json.dumps({"status": "ok"}).encode()

    def runs(self, status: str | None = None, *, query: Mapping[str, str | None] | None = None) -> bytes:
        with self.conn() as c:
            return log_pages.runs_page(c, {"status": status, **(query or {})})

    def run(self, run_id: str) -> bytes:
        with self.conn() as c:
            r = c.execute("SELECT * FROM runs WHERE run_id = ?", (run_id,)).fetchone()
            events = event_page(c, EventFilter(run=run_id), size=MAX_ROWS).rows
            pages = c.execute(
                "SELECT page, method, model, seconds, attempts, tables, rows, warnings FROM pages WHERE run_id = ? "
                "ORDER BY page",
                (run_id,),
            ).fetchall()
            active = [job for job in active_jobs(c) if job.run_id == run_id]
        if r is None and not events:
            return page("Not found", f"<p>No run {esc(run_id)}</p>")
        more = log_pages.logs_link(run_id)
        calls = log_pages.model_calls(events[::-1])
        log = f'<h2>Log events</h2><p>{more}</p><div class="card">{log_pages.event_table(events[::-1])}</div>'
        if r is None:
            stop = "".join(log_pages.cancel_button(job, self.actions.csrf) for job in active)
            body = f"<h2>Run {esc(run_id)}</h2><p>Not finished: it is in progress, or it stopped.</p>{stop}{log}"
            return page(f"Run {run_id}", body)
        keys = ("filename", "status", "error_code", "bank", "rows", "straight_through", "accuracy", "total_s")
        body = (
            f"<h2>Run {esc(run_id)}</h2>"
            f'<div class="card"><div class="scroll">{table([{k: r[k] for k in keys}])}</div></div>'
            f'<h2>Pages</h2><div class="card"><div class="scroll">{table(pages)}</div></div>'
            f'<h2>Model calls</h2><div class="card"><div class="scroll">{table(calls)}</div></div>'
            f"{log}<h2>Metadata</h2>{stored_json(r['metadata_json'])}"
        )
        return page(f"Run {run_id}", body)

    def sql(self, query: str | None) -> bytes:
        links = " · ".join(f'<a href="/sql?q={quote(q)}">{esc(name)}</a>' for name, q in EXAMPLES.items())
        insights = "".join(
            f"<p><b>{group}:</b> "
            + " · ".join(
                f'<a href="/sql?q={quote(i.text())}">{esc(i.question)}</a>' for i in INSIGHTS if i.group == group
            )
            + "</p>"
            for group in GROUPS
        )
        result = ""
        if query:
            result = self._run_sql(query)
        default_query = "SELECT * FROM v_kpi"
        form = (
            f"<p class='muted'>Read-only. Tables: runs, pages, events, services. Views: v_kpi, v_daily, v_input_mix, "
            f"v_recipe_methods, v_recipes, v_banks, v_errors, v_models, v_model_calls, "
            f"v_interfaces.</p><p>{links}</p>{insights}"
            f"<form method=get action=/sql><textarea name=q>{esc(query or default_query)}</textarea>"
            f"<button>Run</button></form>{result}"
        )
        return page("SQL", form)

    def _run_sql(self, query: str) -> str:
        try:
            with self.conn() as c:
                cols, rows = read_only_query(c, query)
        except (ValueError, sqlite3.Error) as exc:
            return f'<p class="err">{esc(exc)}</p>'
        dicts = [dict(zip(cols, r, strict=True)) for r in rows]
        note = f"<p class='muted'>{len(dicts)} row(s){' (limit reached)' if len(dicts) == MAX_ROWS else ''}</p>"
        return note + f'<div class="card"><div class="scroll">{table(dicts)}</div></div>'

    def metrics(self) -> bytes:
        with self.conn() as c:
            return json.dumps(summary(c), indent=2).encode()
