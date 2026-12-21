from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from adapters.sidecar.wire import PRUNE, QUERY, SERVICE_SEEN, answer
from adapters.telemetry.queries import is_read_query, time_limit
from adapters.telemetry.sqlite import open_read_only
from domain.kernel.errors import InvalidRequest, StorageFailed
from ops.frames import Frame

QUERY_ROWS = 20_000
MAX_NAME = 64
MAX_DETAIL = 200
READ_ONLY = "Only SELECT / WITH queries are allowed."

StoreHandler = Callable[[dict[str, Any], bytes], dict[str, Any] | Frame]


class ServiceNotes(Protocol):
    def service_seen(self, name: str, *, ok: bool, detail: str = "") -> None: ...

    def prune(self, days: int) -> None: ...


def deny_attach(action: int, *_: Any) -> int:
    return sqlite3.SQLITE_DENY if action in (sqlite3.SQLITE_ATTACH, sqlite3.SQLITE_DETACH) else sqlite3.SQLITE_OK


def _open(run_db: Path) -> sqlite3.Connection:
    try:
        conn = open_read_only(run_db)
        conn.execute("SELECT 1 FROM runs LIMIT 1").fetchall()
    except sqlite3.Error as exc:
        raise StorageFailed("the run database is not readable") from exc
    conn.set_authorizer(deny_attach)
    return conn


def _rows(conn: sqlite3.Connection, sql: str, args: list[Any] | dict[str, Any]) -> tuple[list[str], list[list[Any]]]:
    with time_limit(conn):
        cur = conn.execute(sql, args)
        rows = [list(row) for row in cur.fetchmany(QUERY_ROWS)]
        return [d[0] for d in cur.description or []], rows


@dataclass
class StoreOps:
    run_db: Path
    notes: ServiceNotes

    def handlers(self) -> dict[str, StoreHandler]:
        return {QUERY: self.query, SERVICE_SEEN: self.seen, PRUNE: self.prune}

    def query(self, body: dict[str, Any], payload: bytes) -> dict[str, Any] | Frame:
        sql, args = body.get("sql"), body.get("args", [])
        if not isinstance(sql, str) or not isinstance(args, list | dict):
            raise InvalidRequest("query needs sql and args")
        if not is_read_query(sql):
            return {"error": READ_ONLY}
        conn = _open(self.run_db)
        try:
            names, rows = _rows(conn, sql, args)
        except sqlite3.Error as exc:
            return {"error": str(exc)}
        finally:
            conn.close()
        return answer({"columns": names}, json.dumps(rows, default=str).encode())

    def seen(self, body: dict[str, Any], payload: bytes) -> dict[str, Any]:
        name, ok, detail = body.get("name"), body.get("ok"), body.get("detail", "")
        if not isinstance(name, str) or not isinstance(ok, bool) or not isinstance(detail, str):
            raise InvalidRequest("service_seen needs a name and a state")
        self.notes.service_seen(name[:MAX_NAME], ok=ok, detail=detail[:MAX_DETAIL])
        return {}

    def prune(self, body: dict[str, Any], payload: bytes) -> dict[str, Any]:
        days = body.get("days")
        if not isinstance(days, int) or isinstance(days, bool) or days < 1:
            raise InvalidRequest("prune needs a positive day count")
        self.notes.prune(days)
        return {}
