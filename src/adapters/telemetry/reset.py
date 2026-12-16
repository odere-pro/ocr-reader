from __future__ import annotations

import os
import sqlite3
from collections.abc import Callable, Sequence
from contextlib import closing
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

from adapters.telemetry.progress import running_ids
from adapters.telemetry.schema import connect
from application.runs.log_reset import LogReset, Scope
from domain.kernel.errors import StorageFailed


class SqliteLogResetter:
    def __init__(
        self,
        path: Path,
        flush: Callable[[], None],
        *,
        event_files: Sequence[Path] = (),
        run_files: Sequence[Path] = (),
    ) -> None:
        self.path, self._flush = path, flush
        self.event_files, self.run_files = tuple(event_files), tuple(run_files)

    def reset(self, scope: Scope) -> LogReset:
        self._flush()
        try:
            done = self._delete(scope)
        except sqlite3.Error as exc:
            raise StorageFailed(f"the log was not reset: {type(exc).__name__}") from exc
        for file in (*self.event_files, *(self.run_files if scope == "all" else ())):
            _empty(file)
        return done

    def _delete(self, scope: Scope) -> LogReset:
        if not self.path.is_file():
            raise sqlite3.OperationalError("no database file")
        with closing(connect(self.path)) as conn:
            conn.isolation_level = None
            conn.execute("BEGIN IMMEDIATE")
            try:
                done = _delete_rows(conn, scope)
                conn.execute("COMMIT")
            except BaseException:
                conn.execute("ROLLBACK")
                raise
            return replace(done, wiped=_wipe(conn))


def _wipe(conn: sqlite3.Connection) -> bool:
    try:
        conn.execute("VACUUM")
        busy = conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0]
    except sqlite3.OperationalError:
        return False
    return not busy


def _delete_rows(conn: sqlite3.Connection, scope: Scope) -> LogReset:
    running = running_ids(conn, datetime.now(UTC))
    marks = ", ".join("?" * len(running))
    events = conn.execute(
        f"DELETE FROM events WHERE run_id IS NULL OR run_id NOT IN ({marks})",  # noqa: S608
        running,
    ).rowcount
    if scope != "all":
        return LogReset(scope, events)
    pages = conn.execute("DELETE FROM pages").rowcount
    return LogReset(scope, events, runs=conn.execute("DELETE FROM runs").rowcount, pages=pages)


def _empty(file: Path) -> None:
    try:
        os.truncate(file, 0)
    except FileNotFoundError:
        return
    except OSError as exc:
        raise StorageFailed(f"the database log was reset, {file.name} was not: {type(exc).__name__}") from exc
