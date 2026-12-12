from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable
from pathlib import Path
from typing import Any

from adapters.telemetry.sqlite import open_read_only


class SqliteRunLookup:
    def __init__(self, path: Path, flush: Callable[[], None] | None = None) -> None:
        self.path = path
        self._flush = flush

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        if self._flush is not None:
            self._flush()
        if not self.path.exists():
            return None
        conn = open_read_only(self.path)
        try:
            row = conn.execute("SELECT metadata_json FROM runs WHERE run_id = ?", (run_id,)).fetchone()
        finally:
            conn.close()
        return json.loads(row[0]) if row and row[0] else None


class SqliteReadinessCheck:
    name = "run_db"

    def __init__(self, path: Path, *, timeout_s: float = 2.0) -> None:
        self.path, self.timeout_s = path, timeout_s

    def check(self) -> str:
        conn = sqlite3.connect(self.path, timeout=self.timeout_s)
        try:
            mode = conn.execute("PRAGMA journal_mode = WAL").fetchone()[0]
            if mode != "wal":
                raise sqlite3.OperationalError(f"journal_mode is {mode}, not wal")
            with conn:
                conn.execute("CREATE TABLE IF NOT EXISTS readiness (id INTEGER PRIMARY KEY, checked TEXT NOT NULL)")
                conn.execute("INSERT OR REPLACE INTO readiness VALUES (1, datetime('now'))")
            row = conn.execute("SELECT checked FROM readiness WHERE id = 1").fetchone()
        finally:
            conn.close()
        if row is None:
            raise sqlite3.OperationalError("readiness row not readable after write")
        return f"journal_mode=wal; wrote and read at {row[0]}"
