"""Jobs in progress, read from the event log."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from adapters.telemetry.progress import MAX_JOBS, RUNNING, STALLED, STALLED_S, _job, active_jobs, running_ids
from adapters.telemetry.sqlite import SqliteRunStore

from .corpus_files import corpus_file
from .test_use_case import GOOD_MD, FakeOCR, req, service

NOW = datetime(2026, 1, 2, 12, 0, tzinfo=UTC)


@pytest.fixture
def store(tmp_path: Path):
    s = SqliteRunStore(tmp_path / "x.db")
    yield s
    s.close()


def emit(store: SqliteRunStore, seconds_ago: float, event: str, run: str = "r1", **fields) -> None:
    store.emit(event, run_id=run, job_id="j1", **fields)
    ts = (NOW - timedelta(seconds=seconds_ago)).isoformat(timespec="milliseconds")
    store._conn.execute("UPDATE events SET ts = ? WHERE id = (SELECT MAX(id) FROM events)", (ts,))


def one(store: SqliteRunStore):
    (job,) = active_jobs(store._conn, NOW)
    return job


@pytest.mark.req("REQ-22")
def test_a_page_in_the_middle(store):
    emit(store, 100, "job.started", filename="a.pdf")
    emit(store, 99, "stage.started", stage="read")
    emit(store, 98, "stage.started", stage="extract")
    emit(store, 98, "page.started", page=1, pages_done=0, pages_total=4)
    assert one(store).fraction == 0.0
    emit(store, 40, "page.ocr", page=1)
    assert one(store).pages_done == 1
    emit(store, 40, "page.started", page=2, pages_done=1, pages_total=4)
    job = one(store)
    assert (job.filename, job.stage, job.page, job.pages_done, job.pages_total) == ("a.pdf", "extract", 2, 1, 4)
    assert (job.fraction, job.elapsed_s, job.quiet_s, job.state) == (0.25, 100.0, 40.0, RUNNING)
    emit(store, 10, "page.reread", page=2, reading="retry")
    assert one(store).reading == "retry"
    assert one(store).as_dict()["fraction"] == 0.25


@pytest.mark.req("REQ-22")
def test_stages_without_pages_have_no_fraction(store):
    emit(store, 9, "job.started")
    assert (one(store).stage, one(store).fraction) == ("read", None)
    emit(store, 8, "stage.started", stage="transform")
    assert (one(store).stage, one(store).fraction) == ("transform", None)
    emit(store, 7, "stage.finished", stage="transform")
    assert one(store).stage == "save"


@pytest.mark.req("REQ-22")
@pytest.mark.parametrize("end", ["job.finished", "job.failed", "job.aborted"])
def test_an_ended_job_is_not_active(store, end):
    emit(store, 9, "job.started")
    emit(store, 8, end)
    assert active_jobs(store._conn, NOW) == []


@pytest.mark.req("REQ-22")
def test_a_recorded_run_is_not_active_when_its_last_event_was_lost(store):
    emit(store, 9, "job.started")
    store._conn.execute("INSERT INTO runs (run_id, job_id, created, status) VALUES ('r1', 'j1', '2026', 'ok')")
    assert active_jobs(store._conn, NOW) == []


@pytest.mark.req("REQ-22")
@pytest.mark.parametrize(("quiet", "state"), [(STALLED_S, RUNNING), (STALLED_S + 1, STALLED)])
def test_a_quiet_job_is_stalled_after_the_model_timeout(store, quiet, state):
    emit(store, quiet, "job.started")
    assert one(store).state == state


@pytest.mark.req("REQ-22")
def test_a_dead_job_is_forgotten_after_a_day(store):
    emit(store, 24 * 3600 + 1, "job.started")
    assert active_jobs(store._conn, NOW) == []


@pytest.mark.req("REQ-22")
def test_a_job_whose_events_were_just_deleted_is_left_out(store):
    emit(store, 9, "job.started")
    assert _job(store._conn, "gone", NOW, STALLED_S) is None


@pytest.mark.req("REQ-22")
def test_every_running_job_is_known_to_the_reset(store):
    for n in range(MAX_JOBS + 5):
        emit(store, 60 + n, "job.started", run=f"r{n}")
    emit(store, STALLED_S + 1, "job.started", run="stalled")
    emit(store, 5, "job.started", run="done")
    emit(store, 4, "job.finished", run="done")
    assert set(running_ids(store._conn, NOW)) == {f"r{n}" for n in range(MAX_JOBS + 5)}


@pytest.mark.req("REQ-22")
def test_newest_first(store):
    emit(store, 9, "job.started", run="r1")
    emit(store, 5, "job.started", run="r2")
    assert [j.run_id for j in active_jobs(store._conn, NOW)] == ["r2", "r1"]


@pytest.mark.req("REQ-22")
def test_a_real_parse_is_active_while_the_model_reads(store):
    seen = []

    class Watched(FakeOCR):
        def transcribe(self, page, **kwargs):
            seen.extend(active_jobs(store._conn))
            return super().transcribe(page, **kwargs)

    svc, _, _ = service(Watched([GOOD_MD]))
    svc.events = store
    svc.parse(req(*corpus_file("photo_800px.jpg")))
    assert (seen[0].stage, seen[0].page, seen[0].pages_total) == ("extract", 1, 1)
    assert active_jobs(store._conn) == []
