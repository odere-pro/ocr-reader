"""Pages and filters of the run list."""

from __future__ import annotations

from pathlib import Path

import pytest

from adapters.telemetry.run_log import NONE, RunFilter, run_choices, run_page
from adapters.telemetry.sqlite import SqliteRunStore


@pytest.fixture
def conn(tmp_path: Path):
    s = SqliteRunStore(tmp_path / "x.db")
    for i in range(60):
        s._conn.execute(
            "INSERT INTO runs (run_id, job_id, created, status, bank, file_type, filename, error_code, interface)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (f"run{i:02}", f"job{i:02}", f"2026-01-{1 + i // 10:02}T10:{i:02}:00Z", "failed" if i % 10 == 0 else "ok",
             None if i % 2 else "SEB", "csv", f"a_{i:02}.csv", "empty_file" if i % 10 == 0 else None, "cli"),
        )  # fmt: skip
    yield s._conn
    s.close()


def found(conn, **given: str) -> int:
    flt, notes = RunFilter.of(given)
    assert notes == []
    return run_page(conn, flt).total


@pytest.mark.req("REQ-24")
def test_pages_cover_every_run_once(conn):
    first = run_page(conn, RunFilter(), size=25)
    assert (first.page, first.pages, first.total) == (1, 3, 60)
    rows = [r["run_id"] for n in (1, 2, 3) for r in run_page(conn, RunFilter(), page=n, size=25).rows]
    assert rows == [f"run{i:02}" for i in range(59, -1, -1)]


@pytest.mark.req("REQ-24")
@pytest.mark.parametrize(("asked", "given"), [(0, 1), (-5, 1), (99, 3)])
def test_a_page_outside_the_list_gives_the_nearest_one(conn, asked, given):
    assert run_page(conn, RunFilter(), page=asked, size=25).page == given


@pytest.mark.req("REQ-24")
def test_no_run_is_one_empty_page(conn):
    page = run_page(conn, RunFilter(bank="Nope"))
    assert (page.rows, page.page, page.pages, page.total) == ([], 1, 1, 0)


@pytest.mark.req("REQ-24")
def test_filters(conn):
    assert found(conn, status="failed") == 6
    assert found(conn, bank="SEB") == found(conn, bank=NONE) == 30
    assert found(conn, error_code="empty_file", interface="cli", file_type="csv") == 6
    assert found(conn, text="a_0") == found(conn, text="job0") == 10
    assert found(conn, since="2026-01-02", until="2026-01-02") == 10
    assert found(conn, text="%") == found(conn, text="' OR 1=1 --") == 0


@pytest.mark.req("REQ-24")
def test_a_bad_status_is_ignored_and_named():
    flt, notes = RunFilter.of({"status": "great"})
    assert flt == RunFilter()
    assert notes[0].startswith("status")


@pytest.mark.req("REQ-24")
def test_choices_come_from_the_data(conn):
    choices = run_choices(conn)
    assert choices["bank"] == [NONE, "SEB"]
    assert choices["interface"] == ["cli"]
