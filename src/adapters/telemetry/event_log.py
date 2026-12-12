"""Filtered pages of the ``events`` table, newest first. Used by the dashboard and the debug skill.

A page is cut by event id, not by a row count, so events that arrive meanwhile never move it.

Fields are stored as ASCII JSON, so the text search looks for the text as JSON writes it. The character ``~``
sorts after every time that starts with ``until``. When fewer than a page are newer, the first page shows them
all.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from adapters.telemetry.queries import DEFAULT_PAGE_SIZE, MAX_FILTER_CHARS, day_or_time, like

LEVELS = ("info", "warning", "error", "critical")
MAX_EVENT_NAMES = 100
_DAYS = ("since", "until")


@dataclass(frozen=True)
class EventFilter:
    """Empty fields filter nothing. ``event`` may end in ``*``; ``until`` includes the day or minute it names."""

    level: str = ""
    event: str = ""
    run: str = ""
    job: str = ""
    trace: str = ""
    text: str = ""
    since: str = ""
    until: str = ""

    @classmethod
    def names(cls) -> tuple[str, ...]:
        return tuple(cls.__dataclass_fields__)

    @classmethod
    def of(cls, given: Mapping[str, str | None]) -> tuple[EventFilter, list[str]]:
        """The filter of raw text values, and a note for each value that was ignored."""
        values, notes = clean(given, cls.names())
        if values.get("level") and values["level"] not in LEVELS:
            notes.append(f"level: not one of {', '.join(LEVELS)}")
            del values["level"]
        return cls(**values), notes

    def where(self) -> tuple[str, list[Any]]:
        parts: list[tuple[str, list[Any]]] = []
        for column, value in (("level", self.level), ("run_id", self.run), ("job_id", self.job)):
            if value:
                parts.append((f"{column} = ?", [value]))
        if self.event.endswith("*"):
            parts.append(("event LIKE ? ESCAPE '!'", [like(self.event[:-1]) + "%"]))
        elif self.event:
            parts.append(("event = ?", [self.event]))
        if self.trace:
            pair = f'"trace_id": {json.dumps(self.trace)}'
            parts.append(("fields_json LIKE ? ESCAPE '!'", [f"%{like(pair)}%"]))
        if self.text:
            stored = json.dumps(self.text)[1:-1]
            parts.append(
                (
                    "(event LIKE ? ESCAPE '!' OR fields_json LIKE ? ESCAPE '!')",
                    [f"%{like(self.text)}%", f"%{like(stored)}%"],
                )
            )
        parts += time_parts("ts", self.since, self.until)
        return " AND ".join(sql for sql, _ in parts), [a for _, args in parts for a in args]


@dataclass(frozen=True)
class EventPage:
    rows: list[sqlite3.Row]
    newer: bool
    older: bool


def clean(given: Mapping[str, str | None], names: tuple[str, ...]) -> tuple[dict[str, str], list[str]]:
    """The named values, trimmed and cut, with days checked, and a note for each value that was ignored."""
    values, notes = {}, []
    for name in names:
        value = (given.get(name) or "").strip()[:MAX_FILTER_CHARS]
        if name in _DAYS and value:
            try:
                value = day_or_time(value)
            except (ValueError, OverflowError):
                notes.append(f"{name}: not a day or time")
                continue
        if value:
            values[name] = value
    return values, notes


def time_parts(column: str, since: str, until: str) -> list[tuple[str, list[Any]]]:
    parts: list[tuple[str, list[Any]]] = []
    if since:
        parts.append((f"{column} >= ?", [since]))
    if until:
        parts.append((f"{column} <= ?", [f"{until}~"]))
    return parts


def _select(
    conn: sqlite3.Connection, flt: EventFilter, cursor: str, value: int | None, order: str, limit: int
) -> list[sqlite3.Row]:
    where, args = flt.where()
    if value is not None:
        where, args = f"{where} AND {cursor}" if where else cursor, [*args, value]
    sql = "SELECT id, ts, level, event, run_id, job_id, fields_json FROM events"
    sql += f" WHERE {where}" if where else ""
    return conn.execute(f"{sql} ORDER BY id {order} LIMIT ?", [*args, limit]).fetchall()


def event_page(
    conn: sqlite3.Connection,
    flt: EventFilter,
    *,
    before: int | None = None,
    after: int | None = None,
    size: int = DEFAULT_PAGE_SIZE,
) -> EventPage:
    """The newest ``size`` events, those just before id ``before``, or those just after id ``after``."""
    if after is not None:
        rows = _select(conn, flt, "id > ?", after, "ASC", size + 1)
        if len(rows) > size:
            page = rows[size - 1 :: -1]
            older = bool(_select(conn, flt, "id < ?", page[-1]["id"], "DESC", 1))
            return EventPage(page, newer=True, older=older)
        before = None
    rows = _select(conn, flt, "id < ?", before, "DESC", size + 1)
    newer = before is not None and bool(_select(conn, flt, "id >= ?", before, "ASC", 1))
    return EventPage(rows[:size], newer=newer, older=len(rows) > size)


def event_names(conn: sqlite3.Connection) -> list[str]:
    sql = "SELECT DISTINCT event FROM events ORDER BY event LIMIT ?"
    return [r[0] for r in conn.execute(sql, (MAX_EVENT_NAMES,))]
