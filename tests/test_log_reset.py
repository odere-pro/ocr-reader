"""Reset of the log through the API: what goes, what stays, and who may ask."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest

pytest.importorskip("fastapi")

from adapters.api.app import create_app
from adapters.telemetry import reset as reset_module
from adapters.telemetry.progress import active_jobs
from adapters.telemetry.reset import SqliteLogResetter
from adapters.telemetry.sqlite import SqliteRunStore, open_read_only
from application.log_reset import LogReset, ResetLogs
from domain.errors import StorageFailed
from wiring import ReaderConfig, build_service, build_worker_service

from .test_api import LocalClient, csv_file

CANARY = "CANARY-TEXT-9321"


@pytest.fixture
def config(tmp_path: Path) -> ReaderConfig:
    return ReaderConfig(provider="none", out_dir=tmp_path / "out", recipes_dir=tmp_path / "recipes")


@pytest.fixture
def client(config: ReaderConfig) -> Iterator[LocalClient]:
    with LocalClient(create_app(config=config)) as c:
        c.post("/v1/statements/parse", files={"file": csv_file()})
        yield c


def db_of(config: ReaderConfig) -> Path:
    return config.out_dir / "ocr-reader.db"


def count(config: ReaderConfig, table: str) -> int:
    with open_read_only(db_of(config)) as c:
        return c.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]  # noqa: S608  # fixed names in this file


def kept_files(config: ReaderConfig) -> set[str]:
    return {str(p) for p in config.out_dir.glob("*/*")}


@pytest.mark.req("REQ-24")
def test_the_default_scope_deletes_events_only(client, config):
    runs, files = count(config, "runs"), kept_files(config)
    assert files
    res = client.delete("/v1/logs?confirm=reset")
    assert res.status_code == 200
    body = res.json()
    assert (body["scope"], body["runs"], body["pages"]) == ("events", 0, 0)
    assert body["events"] > 5
    assert count(config, "runs") == runs == 1
    assert kept_files(config) == files
    assert (config.out_dir / "runs.jsonl").stat().st_size > 0
    lines = (config.out_dir / "events.jsonl").read_text().splitlines()
    assert len(lines) == 1
    assert "logs.reset" in lines[0]


@pytest.mark.req("REQ-24")
def test_scope_all_deletes_the_history_and_never_the_job_files(client, config):
    files = kept_files(config)
    (config.recipes_dir / "x").mkdir(parents=True)
    res = client.delete("/v1/logs?confirm=reset&scope=all")
    assert res.json()["runs"] == 1
    assert count(config, "runs") == count(config, "pages") == 0
    assert (config.out_dir / "runs.jsonl").read_text() == ""
    assert kept_files(config) == files
    assert (config.recipes_dir / "x").is_dir()


@pytest.mark.req("REQ-24")
def test_parsing_goes_on_after_a_reset(client, config):
    client.delete("/v1/logs?confirm=reset&scope=all")
    res = client.post("/v1/statements/parse", files={"file": csv_file()})
    assert client.get(f"/v1/runs/{res.json()['run_id']}").status_code == 200


@pytest.mark.req("REQ-24")
@pytest.mark.parametrize("query", ["", "?confirm=yes", "?confirm=reset&scope=runs", "?confirm=RESET"])
def test_a_request_that_is_not_clear_deletes_nothing(client, config, query):
    before = count(config, "runs"), (config.out_dir / "events.jsonl").read_text()
    res = client.delete(f"/v1/logs{query}")
    assert res.status_code == 400
    assert res.json()["error"]["code"] == "invalid_request"
    assert (count(config, "runs"), (config.out_dir / "events.jsonl").read_text()) == before


@pytest.mark.req("REQ-24")
@pytest.mark.parametrize("origin", ["https://evil.example", "null", "", "http://localhost.evil.example", "http://["])
def test_a_page_from_elsewhere_is_refused(client, config, origin):
    res = client.delete("/v1/logs?confirm=reset&scope=all", headers={"Origin": origin})
    assert res.status_code == 403
    assert count(config, "runs") == 1


@pytest.mark.req("REQ-24")
@pytest.mark.parametrize("origin", ["http://localhost:8000", "http://127.0.0.1", "http://[::1]:8000"])
def test_a_local_page_may_reset(client, origin):
    assert client.delete("/v1/logs?confirm=reset", headers={"Origin": origin}).status_code == 200


@pytest.mark.req("REQ-24")
@pytest.mark.parametrize("method", ["get", "post", "put"])
def test_only_delete_resets(client, config, method):
    assert getattr(client, method)("/v1/logs?confirm=reset&scope=all").status_code == 405
    assert count(config, "runs") == 1


@pytest.mark.req("REQ-24")
def test_a_foreign_host_is_refused(client, config):
    assert client.delete("/v1/logs?confirm=reset", headers={"Host": "evil.example"}).status_code == 421
    assert count(config, "runs") == 1


# ------------------------------------------------------------------ the store


@pytest.fixture
def store(tmp_path: Path) -> Iterator[SqliteRunStore]:
    s = SqliteRunStore(tmp_path / "x.db")
    yield s
    s.close()


def resetter(store: SqliteRunStore, **files) -> SqliteLogResetter:
    return SqliteLogResetter(store.path, lambda: None, **files)


@pytest.mark.req("REQ-24")
def test_a_running_job_stays_and_a_stalled_one_goes(store):
    store.emit("job.started", run_id="stalled")
    store._conn.execute("UPDATE events SET ts = strftime('%Y-%m-%dT%H:%M:%f+00:00', 'now', '-1 hour')")
    store._conn.commit()
    store.emit("job.started", run_id="live")
    store.emit("page.started", run_id="live", page=1, pages_done=0, pages_total=2)
    store.emit("job.finished", run_id="done")
    store.emit("log.uvicorn")
    assert resetter(store).reset("all") == LogReset("all", events=3)
    assert [j.run_id for j in active_jobs(store._conn)] == ["live"]


@pytest.mark.req("REQ-24")
def test_deleted_text_does_not_stay_in_the_files(store):
    for _ in range(200):
        store.emit("log.x", message=CANARY)
    assert resetter(store).reset("events").wiped
    left = b"".join(p.read_bytes() for p in store.path.parent.glob("x.db*"))
    assert CANARY.encode() not in left


@pytest.mark.req("REQ-24")
def test_a_reader_in_the_way_is_told(store, monkeypatch):
    real = reset_module.connect
    monkeypatch.setattr(reset_module, "connect", lambda path: patient_for(real(path), 0))
    store.emit("log.x", message=CANARY)
    with open_read_only(store.path) as reader:
        reader.execute("BEGIN")
        reader.execute("SELECT COUNT(*) FROM events").fetchone()
        done = resetter(store).reset("events")
    assert (done.events, done.wiped) == (1, False)


def patient_for(conn: sqlite3.Connection, ms: int) -> sqlite3.Connection:
    conn.execute(f"PRAGMA busy_timeout = {ms}")
    return conn


@pytest.mark.req("REQ-24")
def test_event_ids_go_on_so_that_old_page_links_stay_harmless(store):
    store.emit("a")
    resetter(store).reset("events")
    store.emit("b")
    assert store._conn.execute("SELECT id FROM events").fetchone()[0] == 2


@pytest.mark.req("REQ-24")
def test_a_locked_database_is_a_typed_error_and_loses_nothing(store, tmp_path, monkeypatch):
    log = tmp_path / "events.jsonl"
    log.write_text("x")
    store.emit("a")

    real = reset_module.connect
    monkeypatch.setattr(reset_module, "connect", lambda path: patient_for(real(path), 0))
    store._conn.execute("BEGIN IMMEDIATE")
    with pytest.raises(StorageFailed, match="not reset"):
        resetter(store, event_files=[log]).reset("events")
    store._conn.rollback()
    assert store._conn.execute("SELECT COUNT(*) FROM events").fetchone()[0] == 1
    assert log.read_text() == "x"


@pytest.mark.req("REQ-24")
def test_half_a_reset_is_rolled_back(store):
    store.emit("a")
    store._conn.execute("DROP TABLE pages")
    store._conn.commit()
    with pytest.raises(StorageFailed):
        resetter(store).reset("all")
    assert store._conn.execute("SELECT COUNT(*) FROM events").fetchone()[0] == 1


@pytest.mark.req("REQ-24")
def test_a_missing_database_is_not_created(tmp_path):
    path = tmp_path / "no.db"
    with pytest.raises(StorageFailed):
        SqliteLogResetter(path, lambda: None).reset("all")
    assert not path.exists()


@pytest.mark.req("REQ-24")
def test_a_file_that_cannot_be_emptied_is_told(store, tmp_path):
    (tmp_path / "folder").mkdir()
    with pytest.raises(StorageFailed, match="folder was not"):
        resetter(store, event_files=[tmp_path / "folder"]).reset("events")


@pytest.mark.req("REQ-24")
def test_a_missing_event_file_is_fine(store, tmp_path):
    assert resetter(store, event_files=[tmp_path / "none.jsonl"]).reset("events").events == 0


# ------------------------------------------------------------------ the service


@pytest.mark.req("REQ-24")
def test_a_service_without_a_run_database_says_so():
    with pytest.raises(StorageFailed, match="no run database"):
        build_worker_service().reset_logs("events")


@pytest.mark.req("REQ-24")
def test_the_service_offers_the_port_and_logs_the_reset_in_a_container(config):
    cfg = config.model_copy(update={"content_free_log": True, "run_db": db_of(config)})
    with build_service(cfg) as svc:
        assert isinstance(svc, ResetLogs)
        svc.reset_logs("all")
    with open_read_only(db_of(config)) as c:
        event, fields = c.execute("SELECT event, fields_json FROM events").fetchone()
    assert event == "logs.reset"
    assert '"scope": "all"' in fields
    assert not (config.out_dir / "events.jsonl").exists()
