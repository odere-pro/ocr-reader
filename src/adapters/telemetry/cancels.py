"""Cancel requests in the run database: the API or the dashboard asks, and the process of the job looks.

A request names a run id and nothing else. It is kept for a day, longer than any job is looked at.

``POLL_S`` is how often a running job looks for a cancel. The code opens and closes each transaction itself. A
run that is not running most likely has no process, and nobody else would end it.
"""

from __future__ import annotations

import sqlite3
import threading
import time
from collections.abc import Callable
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from adapters.telemetry.progress import STALLED, UNFINISHED, active_jobs, cancel_ids, oldest, running_ids
from adapters.telemetry.schema import connect
from domain.errors import StorageFailed

POLL_S = 0.5
KEEP_REQUESTS = timedelta(hours=24)


class SqliteRunCancels:
    """``RunCancels``. ``flush`` drains an async writer first, so a job that just started is known."""

    def __init__(
        self,
        path: Path,
        flush: Callable[[], None] | None = None,
        *,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.path, self._flush, self._clock = path, flush, clock
        self._lock = threading.Lock()
        self._known: frozenset[str] = frozenset()
        self._looked: float | None = None

    def active(self) -> list[dict[str, Any]]:
        self._written()
        if not self.path.is_file():
            return []
        try:
            with closing(connect(self.path, read_only=True)) as conn:
                return [job.as_dict() for job in active_jobs(conn)]
        except sqlite3.Error as exc:
            raise StorageFailed(f"the jobs were not read: {type(exc).__name__}") from exc

    def request(self, run_id: str) -> bool:
        self._written()
        if not self.path.is_file():
            return False
        try:
            with closing(connect(self.path)) as conn:
                conn.isolation_level = None
                conn.execute("BEGIN IMMEDIATE")
                try:
                    found = _ask(conn, run_id, datetime.now(UTC))
                    conn.execute("COMMIT")
                except BaseException:
                    conn.execute("ROLLBACK")
                    raise
                return found
        except sqlite3.Error as exc:
            raise StorageFailed(f"the cancel was not stored: {type(exc).__name__}") from exc

    def requested(self, run_id: str) -> bool:
        with self._lock:
            now = self._clock()
            if self._looked is None or now - self._looked >= POLL_S:
                self._known, self._looked = self._read(), now
            return run_id in self._known

    def _read(self) -> frozenset[str]:
        """A database that cannot be read stops no job: what was known before stays known."""
        if not self.path.is_file():
            return frozenset()
        try:
            with closing(connect(self.path, read_only=True)) as conn:
                return cancel_ids(conn)
        except sqlite3.Error:
            return self._known

    def _written(self) -> None:
        if self._flush is not None:
            self._flush()


def _ask(conn: sqlite3.Connection, run_id: str, now: datetime) -> bool:
    sql = f"{UNFINISHED} AND s.run_id = :run"
    if conn.execute(sql, oldest(now) | {"run": run_id}).fetchone() is None:
        return False
    stamp, limit = (t.isoformat(timespec="milliseconds") for t in (now, now - KEEP_REQUESTS))
    conn.execute("DELETE FROM cancel_requests WHERE asked < ?", (limit,))
    conn.execute("INSERT OR IGNORE INTO cancel_requests VALUES (?, ?)", (run_id, stamp))
    if run_id not in running_ids(conn, now):
        conn.execute(
            "INSERT INTO events (ts, run_id, job_id, event, level, fields_json) "
            "SELECT ?, run_id, job_id, 'job.aborted', 'warning', json_object('error', ?) FROM events "
            "WHERE run_id = ? AND event = 'job.started' LIMIT 1",
            (stamp, f"cancelled while {STALLED}", run_id),
        )
    return True
