from __future__ import annotations

import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from adapters.telemetry.event_log import clean, time_parts
from adapters.telemetry.queries import DEFAULT_PAGE_SIZE, like

STATUSES = ("ok", "needs_review", "failed")
NONE = "(none)"
MAX_CHOICES = 100
CHOICE_COLUMNS = ("bank", "file_type", "error_code", "interface")
COLUMNS = (
    "run_id, created, status, error_code, filename, file_type, pages, bank, recipe_method, rows, "
    "parse_errors, balance_breaks, straight_through, accuracy, total_s"
)


@dataclass(frozen=True)
class RunFilter:
    status: str = ""
    bank: str = ""
    file_type: str = ""
    error_code: str = ""
    interface: str = ""
    text: str = ""
    since: str = ""
    until: str = ""

    @classmethod
    def names(cls) -> tuple[str, ...]:
        return tuple(cls.__dataclass_fields__)

    @classmethod
    def of(cls, given: Mapping[str, str | None]) -> tuple[RunFilter, list[str]]:
        values, notes = clean(given, cls.names())
        if values.get("status") and values["status"] not in STATUSES:
            notes.append(f"status: not one of {', '.join(STATUSES)}")
            del values["status"]
        return cls(**values), notes

    def where(self) -> tuple[str, list[Any]]:
        parts: list[tuple[str, list[Any]]] = []
        for column in ("status", *CHOICE_COLUMNS):
            value = getattr(self, column)
            if value == NONE:
                parts.append((f"COALESCE({column}, '') = ''", []))
            elif value:
                parts.append((f"{column} = ?", [value]))
        if self.text:
            found = " OR ".join(f"{c} LIKE ? ESCAPE '!'" for c in ("filename", "run_id", "job_id"))
            parts.append((f"({found})", [f"%{like(self.text)}%"] * 3))
        parts += time_parts("created", self.since, self.until)
        return " AND ".join(sql for sql, _ in parts), [a for _, args in parts for a in args]


@dataclass(frozen=True)
class RunPage:
    rows: list[sqlite3.Row]
    page: int
    pages: int
    total: int


def run_page(conn: sqlite3.Connection, flt: RunFilter, *, page: int = 1, size: int = DEFAULT_PAGE_SIZE) -> RunPage:
    where, args = flt.where()
    tail = f" WHERE {where}" if where else ""
    total = conn.execute(f"SELECT COUNT(*) FROM runs{tail}", args).fetchone()[0]  # noqa: S608
    pages = max(1, -(-total // size))
    page = min(max(1, page), pages)
    sql = f"SELECT {COLUMNS} FROM runs{tail} ORDER BY created DESC, run_id LIMIT ? OFFSET ?"  # noqa: S608
    return RunPage(conn.execute(sql, [*args, size, (page - 1) * size]).fetchall(), page, pages, total)


def run_choices(conn: sqlite3.Connection) -> dict[str, list[str]]:
    return {
        c: [
            r[0]
            for r in conn.execute(
                f"SELECT DISTINCT COALESCE(NULLIF({c}, ''), ?) FROM runs ORDER BY 1 LIMIT ?",  # noqa: S608
                (NONE, MAX_CHOICES),
            )
        ]
        for c in CHOICE_COLUMNS
    }
