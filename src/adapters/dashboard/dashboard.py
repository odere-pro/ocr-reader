from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from adapters.dashboard.actions import Actions
from adapters.dashboard.context import DashboardContext, listens
from adapters.dashboard.views import config, inspector, jobs, listings, numbers, run, sql
from adapters.dashboard.views.cells import to_json
from adapters.telemetry.cancels import SqliteRunCancels
from adapters.telemetry.progress import active_jobs
from adapters.telemetry.sqlite import open_read_only, summary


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

    def inspector_is_on(self) -> bool:
        if self.context.inspector is None:
            return listens(self.context.inspector_url)
        return self.context.inspector.state() == "on"

    def config(self) -> bytes:
        return to_json(config.config(self.context, self.actions.csrf, self.actions.last.get("/config")))

    def inspector(self) -> bytes:
        return to_json(inspector.inspector(self.context, self.actions.csrf, self.actions.last.get("/inspector")))

    def overview(self) -> bytes:
        with self.conn() as c:
            return to_json(numbers.overview(c, self.actions.csrf))

    def metric_tables(self) -> bytes:
        with self.conn() as c:
            return to_json(numbers.metric_tables(c))

    def progress(self) -> bytes:
        with self.conn() as c:
            return to_json(jobs.progress(c, self.actions.csrf, self.actions.last.get("/progress")))

    def logs(self, level: str | None = None, *, query: Mapping[str, str | None] | None = None) -> bytes:
        with self.conn() as c:
            return to_json(listings.logs(c, {"level": level, **(query or {})}))

    def runs(self, status: str | None = None, *, query: Mapping[str, str | None] | None = None) -> bytes:
        with self.conn() as c:
            return to_json(listings.runs(c, {"status": status, **(query or {})}))

    def run(self, run_id: str) -> bytes:
        with self.conn() as c:
            return to_json(run.run(c, self.actions.csrf, run_id))

    def sql(self, query: str | None) -> bytes:
        return to_json(sql.sql(self.conn, query))

    def progress_json(self) -> bytes:
        with self.conn() as c:
            return json.dumps({"jobs": [job.as_dict() for job in active_jobs(c)]}, indent=2).encode()

    def metrics(self) -> bytes:
        with self.conn() as c:
            return json.dumps(summary(c), indent=2).encode()

    def health(self) -> bytes:
        with self.conn() as c:
            c.execute("SELECT COUNT(*) FROM runs").fetchone()
        return json.dumps({"status": "ok"}).encode()
