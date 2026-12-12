"""Pages and filters of the event log."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from adapters.telemetry.event_log import EventFilter, event_names, event_page
from adapters.telemetry.queries import day_or_time, like, page_size, time_limit
from adapters.telemetry.sqlite import SqliteRunStore, open_read_only


@pytest.fixture
def store(tmp_path: Path):
    s = SqliteRunStore(tmp_path / "x.db")
    yield s
    s.close()


def emit_many(store: SqliteRunStore, n: int) -> None:
    for i in range(n):
        store.emit("stage.started", run_id=f"r{i % 2}", job_id="j", stage=f"s{i}")


def ids(page) -> list[int]:
    return [r["id"] for r in page.rows]


def filtered(store: SqliteRunStore, **given: str) -> list[str]:
    flt, notes = EventFilter.of(given)
    assert notes == []
    return [r["event"] for r in event_page(store._conn, flt).rows]


@pytest.mark.req("REQ-26")
def test_walking_back_meets_each_event_once_while_new_ones_arrive(store):
    emit_many(store, 60)
    page = event_page(store._conn, EventFilter(), size=25)
    assert (page.newer, page.older) == (False, True)
    seen = ids(page)
    while page.older:
        emit_many(store, 3)
        page = event_page(store._conn, EventFilter(), before=seen[-1], size=25)
        assert page.newer
        seen += ids(page)
    assert seen == list(range(60, 0, -1))


@pytest.mark.req("REQ-26")
def test_walking_forward_gives_the_same_pages(store):
    emit_many(store, 70)
    oldest = event_page(store._conn, EventFilter(), before=21, size=25)
    assert ids(oldest) == list(range(20, 0, -1))
    nxt = event_page(store._conn, EventFilter(), after=20, size=25)
    assert ids(nxt) == list(range(45, 20, -1))
    assert (nxt.newer, nxt.older) == (True, True)
    last = event_page(store._conn, EventFilter(), after=45, size=25)
    assert ids(last) == list(range(70, 45, -1))
    assert not last.newer


@pytest.mark.req("REQ-26")
def test_a_full_first_page_has_no_older_page_when_nothing_is_left(store):
    emit_many(store, 25)
    page = event_page(store._conn, EventFilter(), size=25)
    assert (len(page.rows), page.newer, page.older) == (25, False, False)


@pytest.mark.req("REQ-26")
def test_each_filter_and_all_together(store):
    store.emit("job.started", run_id="r1", job_id="j1", trace_id="t1", filename="räntan.csv")
    store.emit("job.failed", run_id="r2", job_id="j2", trace_id="t2", error_code="empty_file")
    store.emit("log.uvicorn", level="warning", message="100% busy_now")
    assert filtered(store, level="error") == ["job.failed"]
    assert filtered(store, event="job.*") == ["job.failed", "job.started"]
    assert filtered(store, event="job.started") == ["job.started"]
    assert filtered(store, run="r2") == filtered(store, job="j2") == filtered(store, trace="t2") == ["job.failed"]
    assert filtered(store, text="empty") == ["job.failed"]
    assert filtered(store, text="räntan") == ["job.started"]
    assert filtered(store, level="error", run="r2", text="empty_file", since="2020-01-01") == ["job.failed"]
    assert filtered(store, level="error", run="r1") == []


@pytest.mark.req("REQ-26")
@pytest.mark.parametrize(("text", "hits"), [("100%", 1), ("busy_now", 1), ("%", 1), ("_now", 1), ("1%b", 0), ("!", 0)])
def test_wildcards_in_the_text_are_plain_characters(store, text, hits):
    store.emit("log.x", message="100% busy_now")
    store.emit("log.y", message="100 busyXnow")
    assert len([e for e in filtered(store, text=text) if e == "log.x"]) == hits
    assert "log.y" not in filtered(store, text=text)


@pytest.mark.req("REQ-26")
@pytest.mark.parametrize("evil", ["' OR 1=1 --", '"; DROP TABLE events; --', "\\", "')"])
def test_a_filter_value_is_never_sql(store, evil):
    store.emit("job.started", run_id="r1")
    for name in EventFilter.names():
        flt, _ = EventFilter.of({name: evil})
        event_page(store._conn, flt)
    assert store._conn.execute("SELECT COUNT(*) FROM events").fetchone()[0] == 1


@pytest.mark.req("REQ-26")
def test_until_includes_the_day_it_names(store):
    for ts in ("2026-01-01T23:59:59.999+00:00", "2026-01-02T00:00:00.000+00:00", "2026-01-03T00:00:00.000+00:00"):
        store._conn.execute("INSERT INTO events (ts, event, level) VALUES (?, ?, 'info')", (ts, ts[:10]))
    assert filtered(store, since="2026-01-02", until="2026-01-02") == ["2026-01-02"]
    assert filtered(store, until="2026-01-01T23:59") == ["2026-01-01"]


@pytest.mark.req("REQ-26")
def test_a_bad_value_is_ignored_and_named():
    flt, notes = EventFilter.of({"level": "loud", "since": "yesterday", "text": " a ", "nope": "x"})
    assert flt == EventFilter(text="a")
    assert [n.split(":")[0] for n in notes] == ["since", "level"]


@pytest.mark.req("REQ-24")
def test_small_helpers():
    assert day_or_time("2026-01-02T10:30+02:00") == "2026-01-02T08:30"
    assert day_or_time("2026-01-02T10:30:05") == "2026-01-02T10:30:05"
    assert like("a%_!") == "a!%!_!!"
    assert [page_size(x) for x in ("100", "7", "", None)] == [100, 50, 50, 50]


@pytest.mark.req("REQ-24")
def test_event_names(store):
    store.emit("b")
    store.emit("a")
    store.emit("b")
    assert event_names(store._conn) == ["a", "b"]


@pytest.mark.req("REQ-26")
def test_a_query_past_its_time_is_stopped(store):
    slow = "WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n) SELECT COUNT(*) FROM n"
    with time_limit(store._conn, 0.01), pytest.raises(sqlite3.OperationalError, match="interrupted"):
        store._conn.execute(slow).fetchone()


@pytest.mark.req("REQ-26")
def test_a_database_without_the_new_indexes_is_read(store):
    emit_many(store, 3)
    for index in ("events_ts", "events_event", "events_level"):
        store._conn.execute(f"DROP INDEX {index}")
    store._conn.commit()
    with open_read_only(store.path) as c:
        assert len(event_page(c, EventFilter(event="stage.started", since="2020-01-01")).rows) == 3
