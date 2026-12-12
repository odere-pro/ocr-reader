"""Jobs in progress, read from their events: which stage, which page, and when they were last heard of.

``STALLED_S`` is the model's read timeout (600 s) and a margin. ``SAVING`` is the stage between the last stage
and the end. ``reading`` is a further reading of the page: retry, band-1, and so on. A reset can come between
the two queries, so the result can be empty.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime, timedelta
from typing import Any

STALLED_S = 660.0
FORGET_AFTER = timedelta(hours=24)
MAX_JOBS = 50
RUNNING, STALLED, CANCELLING = "running", "stalled", "cancelling"
SAVING = "save"

UNFINISHED = (
    "SELECT s.run_id FROM events s WHERE s.event = 'job.started' AND s.ts >= :oldest"
    " AND NOT EXISTS (SELECT 1 FROM events e WHERE e.run_id = s.run_id"
    " AND e.event IN ('job.finished', 'job.failed', 'job.aborted'))"
    " AND NOT EXISTS (SELECT 1 FROM runs r WHERE r.run_id = s.run_id)"
)
HEARD = " AND EXISTS (SELECT 1 FROM events l WHERE l.run_id = s.run_id AND l.ts >= :heard)"


@dataclass(frozen=True)
class ActiveJob:
    run_id: str
    job_id: str | None
    filename: str | None
    started: str
    last_event: str
    stage: str = "read"
    page: int | None = None
    pages_done: int | None = None
    pages_total: int | None = None
    reading: str | None = None
    elapsed_s: float = 0.0
    quiet_s: float = 0.0
    state: str = RUNNING

    @property
    def fraction(self) -> float | None:
        """Pages read of all pages. None outside ``extract``: nothing there can be counted."""
        if self.stage != "extract" or not self.pages_total or self.pages_done is None:
            return None
        return min(1.0, self.pages_done / self.pages_total)

    def as_dict(self) -> dict[str, Any]:
        return asdict(self) | {"fraction": self.fraction}


def active_jobs(
    conn: sqlite3.Connection, now: datetime | None = None, *, stalled_s: float = STALLED_S
) -> list[ActiveJob]:
    """Jobs that started and did not end, newest first."""
    now = now or datetime.now(UTC)
    ids = [r[0] for r in conn.execute(f"{UNFINISHED} ORDER BY s.id DESC LIMIT {MAX_JOBS}", oldest(now))]
    asked = cancel_ids(conn)
    jobs = (_job(conn, run_id, now, stalled_s) for run_id in ids)
    return [
        replace(job, state=CANCELLING) if job.state == RUNNING and job.run_id in asked else job
        for job in jobs
        if job is not None
    ]


def cancel_ids(conn: sqlite3.Connection) -> frozenset[str]:
    """The runs that were asked to stop. None in a database of an older version."""
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='cancel_requests'").fetchone():
        return frozenset()
    return frozenset(r[0] for r in conn.execute("SELECT run_id FROM cancel_requests"))


def running_ids(conn: sqlite3.Connection, now: datetime) -> list[str]:
    """The runs of all jobs that are in progress and not stalled."""
    heard = (now - timedelta(seconds=STALLED_S)).astimezone(UTC).isoformat(timespec="milliseconds")
    sql = UNFINISHED + HEARD
    return [r[0] for r in conn.execute(sql, oldest(now) | {"heard": heard})]


def oldest(now: datetime) -> dict[str, str]:
    """A job that started before this is not looked at any more."""
    return {"oldest": (now - FORGET_AFTER).astimezone(UTC).isoformat(timespec="milliseconds")}


def _job(conn: sqlite3.Connection, run_id: str, now: datetime, stalled_s: float) -> ActiveJob | None:
    sql = "SELECT ts, event, job_id, fields_json FROM events WHERE run_id = ? ORDER BY id"
    rows = conn.execute(sql, (run_id,)).fetchall()
    if not rows:
        return None
    job = ActiveJob(run_id, rows[0]["job_id"], None, rows[0]["ts"], rows[-1]["ts"])
    for row in rows:
        job = _after(job, row["event"], json.loads(row["fields_json"] or "{}"))
    quiet = _seconds(job.last_event, now)
    return replace(
        job, elapsed_s=_seconds(job.started, now), quiet_s=quiet, state=STALLED if quiet > stalled_s else RUNNING
    )


def _seconds(since: str, now: datetime) -> float:
    return round(max(0.0, (now - datetime.fromisoformat(since)).total_seconds()), 1)


def _after(job: ActiveJob, event: str, fields: dict[str, Any]) -> ActiveJob:
    match event:
        case "job.started":
            return replace(job, filename=fields.get("filename"))
        case "stage.started":
            return replace(job, stage=str(fields.get("stage")), page=None, reading=None)
        case "stage.finished" if fields.get("stage") == "transform":
            return replace(job, stage=SAVING, page=None, reading=None)
        case "page.started":
            done, total = fields.get("pages_done"), fields.get("pages_total")
            return replace(job, page=fields.get("page"), pages_done=done, pages_total=total, reading=None)
        case "page.reread":
            return replace(job, page=fields.get("page"), reading=fields.get("reading") or "again")
        case "page.ocr" | "page.failed" if job.pages_done is not None:
            return replace(job, pages_done=job.pages_done + 1, reading=None)
    return job
