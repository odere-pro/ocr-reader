"""The pages that list events, runs and jobs in progress: filters, paging, and a popup with the whole event.

The popup is the browser's own (``popover``), so the page needs no script."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Mapping
from dataclasses import asdict
from typing import Any

from adapters.dashboard.actions import Result, button
from adapters.dashboard.json_view import stored_json
from adapters.dashboard.markup import badge, bar, esc, field, heading, link, notes, page, run_link, select, table
from adapters.dashboard.tips import LOG_FILTERS, RUN_FILTERS
from adapters.telemetry.event_log import LEVELS, EventFilter, event_names, event_page
from adapters.telemetry.progress import CANCELLING, ActiveJob, active_jobs
from adapters.telemetry.queries import PAGE_SIZES, page_size, time_limit
from adapters.telemetry.run_log import STATUSES, RunFilter, run_choices, run_page

Query = Mapping[str, str | None]
REFRESH_S = 2
FINISHED_SHOWN = 10
MAX_SUMMARY = 120
MAX_DIGITS = 15
_TEXT = '<input type="search" value="{value}" {attrs}>'
_TIME = '<input type="datetime-local" step="1" value="{value}" {attrs}>'
_EVENT = '<input list="event-names" value="{value}" {attrs}>'
TOO_SLOW = '<p class="err">This search took too long. Choose a shorter time or fewer words.</p>'


def logs_page(conn: sqlite3.Connection, query: Query) -> bytes:
    flt, ignored = EventFilter.of(query)
    before, after = (_number(query, name, ignored) for name in ("before", "after"))
    size = page_size(query.get("size"))
    names: list[str] = []
    try:
        with time_limit(conn):
            names = event_names(conn)
            found = event_page(conn, flt, before=before, after=after, size=size)
    except sqlite3.OperationalError as exc:
        _only_slow(exc)
        return page("Logs", notes(ignored) + _log_form(flt, size, names) + TOO_SLOW)
    kept = asdict(flt) | {"size": size}
    older = {"before": found.rows[-1]["id"]} if found.rows else {}
    newer = {"after": found.rows[0]["id"]} if found.rows else {}
    pager = (
        '<p class="pager">'
        + link("/logs", kept, "Newest", on=found.newer)
        + link("/logs", kept | newer, "Newer", on=found.newer)
        + link("/logs", kept | older, "Older", on=found.older)
        + f'<span class="muted">{len(found.rows)} event(s) on this page</span></p>'
    )
    body = notes(ignored) + _log_form(flt, size, names) + pager
    body += f'<div class="card">{event_table(found.rows)}</div>{pager if found.rows else ""}'
    return page("Logs", body)


def runs_page(conn: sqlite3.Connection, query: Query) -> bytes:
    flt, ignored = RunFilter.of(query)
    number = _number(query, "page", ignored) or 1
    size = page_size(query.get("size"))
    choices: dict[str, list[str]] = {}
    try:
        with time_limit(conn):
            choices = run_choices(conn)
            found = run_page(conn, flt, page=number, size=size)
    except sqlite3.OperationalError as exc:
        _only_slow(exc)
        return page("Runs", notes(ignored) + _run_form(flt, size, choices) + TOO_SLOW)
    kept = asdict(flt) | {"size": size}
    pager = (
        '<p class="pager">'
        + link("/runs", kept | {"page": found.page - 1}, "Previous", on=found.page > 1)
        + link("/runs", kept | {"page": found.page + 1}, "Next", on=found.page < found.pages)
        + f'<span class="muted">Page {found.page} of {found.pages}, {found.total} run(s)</span></p>'
    )
    body = notes(ignored) + _run_form(flt, size, choices) + pager
    body += f'<div class="card"><div class="scroll">{table(found.rows, "run_id")}</div></div>'
    return page("Runs", body)


def progress_page(conn: sqlite3.Connection, csrf: str, last: Result | None) -> bytes:
    recent = conn.execute(
        "SELECT run_id, created, status, error_code, filename, file_type, pages, rows, total_s FROM runs"
        " ORDER BY created DESC LIMIT ?",
        (FINISHED_SHOWN,),
    ).fetchall()
    said = (
        f'<p class="err">{esc(last.at)}: {esc(last.text)}</p>'
        if last is not None and not last.ok and last.recent
        else ""
    )
    body = (
        f'<h2>In progress</h2>{said}<div class="card fit">{progress_table(active_jobs(conn), csrf)}</div>'
        f'<h2>Last finished</h2><div class="card fit">{table(recent, "run_id")}</div>'
    )
    return page("Progress", body, refresh_s=REFRESH_S)


def cancel_button(job: ActiveJob, csrf: str) -> str:
    return "" if job.state == CANCELLING else button("/progress/cancel", "Cancel", csrf, run_id=job.run_id)


def progress_table(jobs: list[ActiveJob], csrf: str) -> str:
    if not jobs:
        return '<p class="muted">No file is being read.</p>'
    columns = ("run_id", "filename", "stage", "progress", "now", "elapsed", "last event", "state", "cancel")
    rows = "".join(
        "<tr>"
        + "".join(f"<td>{cell}</td>" for cell in (
            run_link(j.run_id), esc(j.filename), esc(j.stage), _progress(j), _now(j), duration(j.elapsed_s),
            duration(j.quiet_s), f'<span class="st-{j.state}">{j.state}</span>',
            cancel_button(j, csrf),
        ))
        + "</tr>"
        for j in jobs
    )  # fmt: skip
    return f"<table><tr>{''.join(heading(c) for c in columns)}</tr>{rows}</table>"


CALL_FIELDS = ("role", "page", "model", "tokens_in", "tokens_out", "seconds", "outcome")


def model_calls(events: list[sqlite3.Row] | list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The model calls of one run, in order."""
    found = []
    for row in events:
        if row["event"] != "model.call":
            continue
        try:
            fields = json.loads(row["fields_json"])
        except (TypeError, ValueError, RecursionError):
            continue
        if not isinstance(fields, dict):
            continue
        found.append({"ts": row["ts"], **{k: fields.get(k) for k in CALL_FIELDS}})
    return found


def _progress(job: ActiveJob) -> str:
    if job.fraction is None:
        return "-"
    return bar(job.pages_done or 0, job.pages_total or 1)


def _now(job: ActiveJob) -> str:
    if job.page is None:
        return ""
    return esc(f"page {job.page}" + (f", {job.reading}" if job.reading else ""))


def duration(seconds: float) -> str:
    minutes, rest = divmod(int(seconds), 60)
    return f"{minutes} min {rest} s" if minutes else f"{rest} s"


def logs_link(run_id: str) -> str:
    return link("/logs", {"run": run_id}, "Show in Logs")


def event_table(rows: list[sqlite3.Row]) -> str:
    """One line per event; a click anywhere on it opens the popup with all of it."""
    if not rows:
        return '<p class="muted">No events.</p>'
    head = "".join(heading(c) for c in ("ts", "level", "event", "run_id", "details"))
    lines = "".join(_line(r) for r in rows)
    popups = "".join(_popup(r) for r in rows)
    return f'<div class="scroll"><table class="events"><tr>{head}</tr>{lines}</table></div>{popups}'


def _line(r: sqlite3.Row) -> str:
    return (
        f"<tr><td>{esc(r['ts'])}</td><td>{badge(r['level'])}</td>"
        f'<td><button type="button" class="open" popovertarget="ev{r["id"]}">{esc(r["event"])}</button></td>'
        f"<td>{run_link(r['run_id'])}</td><td class='muted'>{esc(summary_of(r['fields_json']))}</td></tr>"
    )


def _popup(r: sqlite3.Row) -> str:
    name = f"ev{r['id']}"
    facts = [("time", esc(r["ts"])), ("run", run_link(r["run_id"])), ("job", esc(r["job_id"]))]
    head = "".join(f"<dt>{k}</dt><dd>{v}</dd>" for k, v in facts if v)
    return (
        f'<div class="popup" popover id="{name}" role="dialog" aria-label="{esc(r["event"])}">'
        f'<button type="button" class="close" popovertarget="{name}" popovertargetaction="hide" autofocus>'
        "Close</button>"
        f"<h3>{badge(r['level'])} {esc(r['event'])}</h3><dl>{head}</dl>{stored_json(r['fields_json'])}</div>"
    )


def summary_of(fields_json: str | None) -> str:
    try:
        fields = json.loads(fields_json or "{}")
    except (ValueError, RecursionError):
        fields = None
    if not isinstance(fields, dict):
        return (fields_json or "")[:MAX_SUMMARY]
    text = " ".join(f"{k}={v}" for k, v in fields.items() if k != "trace_id" and v is not None)
    flat = " ".join(text.split())
    return flat if len(flat) <= MAX_SUMMARY else flat[:MAX_SUMMARY] + "…"


def _log_form(flt: EventFilter, size: int, names: list[str]) -> str:
    controls = {name: _TEXT for name in EventFilter.names()} | {
        "level": select(flt.level, list(LEVELS)), "event": _EVENT, "since": _TIME, "until": _TIME,
    }  # fmt: skip
    known = "".join(f'<option value="{esc(n)}">' for n in names)
    return _form("/logs", asdict(flt), size, controls, LOG_FILTERS) + f'<datalist id="event-names">{known}</datalist>'


def _run_form(flt: RunFilter, size: int, choices: dict[str, list[str]]) -> str:
    values = asdict(flt)
    controls = {name: select(values[name], known) for name, known in choices.items()}
    controls = {name: _TEXT for name in RunFilter.names()} | controls
    controls |= {"status": select(flt.status, list(STATUSES)), "since": _TIME, "until": _TIME}
    return _form("/runs", values, size, controls, RUN_FILTERS)


def _form(path: str, values: dict[str, Any], size: int, controls: dict[str, str], tips: dict[str, str]) -> str:
    shown = values | {name: _as_time(values[name], end) for name, end in (("since", "00:00"), ("until", "23:59"))}
    fields = "".join(field(name, shown[name], tips[name], control) for name, control in controls.items())
    fields += field("size", "", tips["size"], select(str(size), [str(n) for n in PAGE_SIZES], empty=False))
    buttons = f'<button>Filter</button><a href="{path}">Clear</a>'
    return f'<form class="filters" method="get" action="{path}">{fields}{buttons}</form>'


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
    """A stopped query is told on the page; any other database error is the server's to answer."""
    if "interrupted" not in str(exc):
        raise exc
