from __future__ import annotations

import sqlite3
from collections.abc import Mapping, Sequence
from dataclasses import asdict
from typing import Any
from urllib.parse import urlencode

from adapters.dashboard.tips import LOG_FILTERS, RUN_FILTERS
from adapters.dashboard.views.cells import table
from adapters.dashboard.views.events import log_event
from adapters.telemetry.event_log import LEVELS, EventFilter, EventPage, event_names, event_page
from adapters.telemetry.queries import PAGE_SIZES, page_size, time_limit
from adapters.telemetry.run_log import CHOICE_COLUMNS, STATUSES, RunFilter, RunPage, run_choices, run_page

Query = Mapping[str, str | None]
MAX_DIGITS = 15
DAY_ENDS = {"since": "00:00", "until": "23:59"}


def logs(conn: sqlite3.Connection, query: Query) -> dict[str, Any]:
    flt, ignored = EventFilter.of(query)
    before, after = (_number(query, name, ignored) for name in ("before", "after"))
    size = page_size(query.get("size"))
    names: list[str] = []
    found = None
    try:
        with time_limit(conn):
            names = event_names(conn)
            found = event_page(conn, flt, before=before, after=after, size=size)
    except sqlite3.OperationalError as exc:
        _only_slow(exc)
    return {
        "filters": _filters(asdict(flt), size, {"level": LEVELS}, {"event": names}, LOG_FILTERS),
        "ignored": ignored,
        "slow": found is None,
        "pager": [] if found is None else _log_pager(found, asdict(flt) | {"size": size}),
        "note": "" if found is None else f"{len(found.rows)} event(s) on this page",
        "events": [] if found is None else [log_event(row) for row in found.rows],
    }


def runs(conn: sqlite3.Connection, query: Query) -> dict[str, Any]:
    flt, ignored = RunFilter.of(query)
    page = _number(query, "page", ignored) or 1
    size = page_size(query.get("size"))
    choices: dict[str, list[str]] = {name: [] for name in CHOICE_COLUMNS}
    found = None
    try:
        with time_limit(conn):
            choices = run_choices(conn)
            found = run_page(conn, flt, page=page, size=size)
    except sqlite3.OperationalError as exc:
        _only_slow(exc)
    return {
        "filters": _filters(asdict(flt), size, {"status": STATUSES, **choices}, {}, RUN_FILTERS),
        "ignored": ignored,
        "slow": found is None,
        "pager": [] if found is None else _run_pager(found, asdict(flt) | {"size": size}),
        "note": "" if found is None else f"Page {found.page} of {found.pages}, {found.total} run(s)",
        "table": table([] if found is None else found.rows),
    }


def logs_link(run_id: str) -> str:
    return _href("/logs", {"run": run_id})


def _log_pager(found: EventPage, kept: dict[str, Any]) -> list[dict[str, Any]]:
    older = {"before": found.rows[-1]["id"]} if found.rows else {}
    newer = {"after": found.rows[0]["id"]} if found.rows else {}
    return [
        _link("Newest", "/logs", kept, on=found.newer),
        _link("Newer", "/logs", kept | newer, on=found.newer),
        _link("Older", "/logs", kept | older, on=found.older),
    ]


def _run_pager(found: RunPage, kept: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        _link("Previous", "/runs", kept | {"page": found.page - 1}, on=found.page > 1),
        _link("Next", "/runs", kept | {"page": found.page + 1}, on=found.page < found.pages),
    ]


def _link(label: str, path: str, query: Mapping[str, Any], *, on: bool) -> dict[str, Any]:
    return {"label": label, "href": _href(path, query) if on else None}


def _href(path: str, query: Mapping[str, Any]) -> str:
    given = {name: value for name, value in query.items() if value not in ("", None)}
    return path + ("?" + urlencode(given) if given else "")


def _filters(
    values: dict[str, str],
    size: int,
    closed: Mapping[str, Sequence[str]],
    suggested: Mapping[str, Sequence[str]],
    tips: dict[str, str],
) -> list[dict[str, Any]]:
    fields = []
    for name, value in values.items():
        if name in DAY_ENDS:
            fields.append(_field(name, _as_time(value, DAY_ENDS[name]), tips, "time"))
        elif name in closed:
            fields.append(_field(name, value, tips, "choice", _with(value, closed[name]), any_value=True))
        elif name in suggested:
            fields.append(_field(name, value, tips, "suggest", suggested[name]))
        else:
            fields.append(_field(name, value, tips, "text"))
    return [*fields, _field("size", str(size), tips, "choice", [str(n) for n in PAGE_SIZES])]


def _field(
    name: str, value: str, tips: dict[str, str], kind: str, choices: Sequence[str] = (), *, any_value: bool = False
) -> dict[str, Any]:
    label = name.replace("_", " ").capitalize()
    return {
        "name": name,
        "label": label,
        "value": value,
        "help": tips[name],
        "kind": kind,
        "choices": list(choices),
        "any": any_value,
    }


def _with(value: str, choices: Sequence[str]) -> Sequence[str]:
    return choices if not value or value in choices else [value, *choices]


def _as_time(value: str, end: str) -> str:
    return f"{value}T{end}" if value and "T" not in value else value


def _number(query: Query, name: str, ignored: list[str]) -> int | None:
    text = query.get(name) or ""
    if not text:
        return None
    if text.isascii() and text.isdigit() and len(text) <= MAX_DIGITS:
        return int(text)
    ignored.append(f"{name}: not a number")
    return None


def _only_slow(exc: sqlite3.OperationalError) -> None:
    if "interrupted" not in str(exc):
        raise exc
