from __future__ import annotations

import sqlite3
from typing import Any

from adapters.dashboard.actions import Result
from adapters.dashboard.views.cells import number, table
from adapters.telemetry.progress import ActiveJob, active_jobs

FINISHED_SHOWN = 10
FINISHED = (
    "SELECT run_id, created, status, error_code, filename, file_type, pages, rows, total_s FROM runs"
    " ORDER BY created DESC LIMIT ?"
)


def progress(conn: sqlite3.Connection, csrf: str, last: Result | None) -> dict[str, Any]:
    recent = conn.execute(FINISHED, (FINISHED_SHOWN,)).fetchall()
    failed = last if last is not None and not last.ok and last.recent else None
    return {"csrf": csrf, "said": said(failed), "jobs": jobs(conn), "finished": table(recent)}


def jobs(conn: sqlite3.Connection, run_id: str | None = None) -> list[dict[str, Any]]:
    return [_job(job) for job in active_jobs(conn) if run_id in (None, job.run_id)]


def said(result: Result | None) -> dict[str, Any] | None:
    return None if result is None else {"ok": result.ok, "at": result.at, "text": result.text}


def duration(seconds: float) -> str:
    minutes, rest = divmod(int(seconds), 60)
    return f"{minutes} min {rest} s" if minutes else f"{rest} s"


def _job(job: ActiveJob) -> dict[str, Any]:
    return {
        "run_id": job.run_id,
        "filename": None if job.filename is None else str(job.filename),
        "stage": job.stage,
        "now": _now(job),
        "pages_done": number(job.pages_done),
        "pages_total": number(job.pages_total),
        "fraction": number(job.fraction),
        "elapsed": duration(job.elapsed_s),
        "quiet": duration(job.quiet_s),
        "state": job.state,
    }


def _now(job: ActiveJob) -> str:
    if job.page is None:
        return ""
    return f"page {job.page}" + (f", {job.reading}" if job.reading else "")
