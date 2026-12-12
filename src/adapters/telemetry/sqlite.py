"""Local SQLite run store: one row per run, per-page rows, structured events, and metric views.

Plain SQL on purpose, so any SQLite client (sqlite3, DBeaver, Datasette, the built-in dashboard) can query it.
Schema, the async writer and read helpers live in sibling modules; their names are re-exported here.

``MAX_ADDED_RUNS`` is the number of runs that other processes may add to the database. A write commits on
every return and rolls back on an error, so no lock is left behind. The class has two parts: the event sink
and the run recorder.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Literal

from adapters.telemetry.async_store import _STOP as _STOP
from adapters.telemetry.async_store import AsyncRunStore as AsyncRunStore
from adapters.telemetry.async_store import _log as _log
from adapters.telemetry.queries import percentile as percentile
from adapters.telemetry.queries import summary as summary
from adapters.telemetry.schema import RUN_COLUMNS as RUN_COLUMNS
from adapters.telemetry.schema import SCHEMA, migrate
from adapters.telemetry.schema import connect as _connect
from adapters.telemetry.sinks import ERROR_SUFFIXES, redact_fields
from domain.errors import StorageFailed

MAX_ADDED_RUNS = 10_000


def _first(meta: dict[str, Any], *paths: tuple[str, ...]) -> Any:
    """First non-None value at any key path in ``meta``; None when absent (fields may not exist yet)."""
    for path in paths:
        cur: Any = meta
        for key in path:
            cur = cur.get(key) if isinstance(cur, dict) else None
        if cur is not None:
            return cur
    return None


def open_read_only(path: Path | str) -> sqlite3.Connection:
    return _connect(Path(path), read_only=True)


class SqliteRunStore:
    """``EventSink`` + ``RunRecorder``. Thread-safe for one process; WAL lets the dashboard read concurrently."""

    def __init__(self, path: Path | str, *, redact: bool = True) -> None:
        self.redact = redact
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = _connect(self.path)
        with self._lock:
            self._migrate()
            self._conn.executescript(SCHEMA)
            self._conn.commit()
        self.path.chmod(0o600)

    def _migrate(self) -> None:
        """Older databases: add new run columns, and drop views so the current definitions are recreated."""
        migrate(self._conn)

    def _clean(self, fields: dict[str, Any]) -> dict[str, Any]:
        return redact_fields(fields) if self.redact else fields

    def emit(self, event: str, **fields: Any) -> None:
        level = fields.pop("level", None) or ("error" if event.endswith(ERROR_SUFFIXES) else "info")
        row = (
            datetime.now(UTC).isoformat(timespec="milliseconds"),
            fields.get("run_id"),
            fields.get("job_id"),
            event,
            level,
            json.dumps(self._clean({k: v for k, v in fields.items() if k not in ("run_id", "job_id")}), default=str),
        )
        with self._lock:
            self._conn.execute(
                "INSERT INTO events (ts, run_id, job_id, event, level, fields_json) VALUES (?,?,?,?,?,?)", row
            )
            self._conn.commit()

    def add_run(self, meta: dict[str, Any]) -> bool:
        """Store a run another process did. False when it is known: an insert, so two callers cannot both win."""
        try:
            with self._lock:
                count = self._conn.execute("SELECT COUNT(*) FROM runs").fetchone()[0]
            if count >= MAX_ADDED_RUNS:
                raise StorageFailed("the run database is full")
            return self._write_run(meta, "IGNORE")
        except sqlite3.Error as exc:
            raise StorageFailed(f"the run was not stored: {type(exc).__name__}") from exc

    def record_run(self, meta: dict[str, Any]) -> None:
        self._write_run(meta, "REPLACE")

    def _write_run(self, meta: dict[str, Any], on_conflict: Literal["IGNORE", "REPLACE"]) -> bool:
        q, bc, ext = (
            meta.get("quality", {}),
            meta.get("quality", {}).get("balance_check", {}),
            meta.get("extraction", []),
        )
        ocr_pages = [p for p in ext if p.get("method") != "sheet"]
        row = {
            "run_id": meta["run_id"],
            "job_id": meta["job_id"],
            "created": str(meta["created"]),
            "status": meta["status"],
            "error_code": meta.get("error_code"),
            "filename": self._clean({"filename": meta["input"]["filename"]})["filename"],
            "file_type": meta["input"]["file_type"],
            "size_bytes": meta["input"]["size_bytes"],
            "pages": meta["input"].get("pages"),
            "bank": meta.get("bank", {}).get("name"),
            "bank_method": meta.get("bank", {}).get("method"),
            "bank_confidence": meta.get("bank", {}).get("confidence"),
            "recipe_id": meta.get("recipe", {}).get("id"),
            "recipe_method": meta.get("recipe", {}).get("method"),
            "recipe_saved": int(bool(meta.get("recipe", {}).get("saved"))),
            "recipe_revisions": meta.get("recipe", {}).get("revisions", 0),
            "model": meta.get("models", {}).get("model"),
            "models_used": ",".join(meta.get("models", {}).get("used", [])),
            "rows": q.get("rows", 0),
            "parse_errors": q.get("parse_errors", 0),
            "error_rate": q.get("error_rate", 0.0),
            "skipped_lines": q.get("skipped_lines", 0),
            "failed_pages": q.get("failed_pages", 0),
            "balance_links": bc.get("links", 0),
            "balance_breaks": bc.get("breaks", 0),
            "balance_pass_rate": bc.get("pass_rate"),
            "straight_through": int(bool(q.get("straight_through"))),
            "data_verified": int(bool(q.get("data_verified"))),
            "bank_known": int(bool(q.get("bank_known"))),
            "date_flags": q.get("date_check", {}).get("flagged", 0),
            "gate_failures": sum(1 for g in q.get("gates", []) if not g.get("passed", True)),
            "review_reasons": self._clean({"review_reasons": "; ".join(q.get("review_reasons", []))[:2000] or None})[
                "review_reasons"
            ],
            "estimated_quality": q.get("estimated_quality"),
            "accuracy": q.get("accuracy"),
            "total_s": meta.get("timings", {}).get("total_s"),
            "ocr_pages": len(ocr_pages),
            "ocr_retries": sum(max(0, p.get("attempts", 1) - 1) for p in ocr_pages),
            "model_calls": meta.get("models", {}).get("calls", 0),
            "tool_version": meta.get("environment", {}).get("tool_version"),
            "tokens_in": _first(meta, ("models", "tokens_in"), ("models", "prompt_tokens")),
            "tokens_out": _first(meta, ("models", "tokens_out"), ("models", "completion_tokens")),
            "model_seconds": meta.get("models", {}).get("seconds"),
            "trace_id": _first(meta, ("trace_id",), ("environment", "trace_id")),
            "interface": _first(meta, ("interface",), ("environment", "interface")),
            "metadata_json": json.dumps(self._clean(meta), default=str),
        }
        cols = ", ".join(row)
        marks = ", ".join("?" * len(row))
        with self._lock, self._conn:
            added = self._conn.execute(
                f"INSERT OR {on_conflict} INTO runs ({cols}) VALUES ({marks})",  # noqa: S608  # column names are fixed keys; values are bound
                tuple(row.values()),
            ).rowcount
            if not added:
                return False
            self._conn.executemany(
                "INSERT OR REPLACE INTO pages (run_id, page, method, model, seconds, attempts, tables, rows, warnings)"
                " VALUES (?,?,?,?,?,?,?,?,?)",
                [
                    (
                        meta["run_id"],
                        p["page"],
                        p["method"],
                        p.get("model"),
                        p.get("seconds"),
                        p.get("attempts"),
                        p.get("tables"),
                        p.get("rows"),
                        len(p.get("warnings", [])),
                    )
                    for p in ext
                ],
            )
        return True

    def service_seen(self, name: str, *, ok: bool, detail: str = "") -> None:
        now = datetime.now(UTC).isoformat(timespec="seconds")
        with self._lock:
            self._conn.execute("INSERT OR REPLACE INTO services VALUES (?, ?, ?, ?)", (name, now, int(ok), detail))
            self._conn.commit()

    def prune(self, days: int) -> None:
        """Delete runs, their pages and events older than ``days``."""
        limit = (datetime.now(UTC) - timedelta(days=days)).isoformat(timespec="milliseconds")
        with self._lock:
            self._conn.execute(
                "DELETE FROM pages WHERE run_id IN (SELECT run_id FROM runs WHERE created < ?)", (limit,)
            )
            self._conn.execute("DELETE FROM runs WHERE created < ?", (limit,))
            self._conn.execute("DELETE FROM events WHERE ts < ?", (limit,))
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()
