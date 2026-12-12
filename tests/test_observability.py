"""Run store, metric views, logs and the dashboard."""

from __future__ import annotations

import json
import logging
import sqlite3
import threading
import urllib.request

import pytest

from adapters.banks.toml_registry import TomlBankRegistry
from adapters.dashboard import Dashboard, serve
from adapters.readers import FileReader
from adapters.recipes import MemoryRecipeStore
from adapters.store.fs import FsArtifactStore, safe_name
from adapters.store.memory import MemoryArtifactStore
from adapters.telemetry.sinks import JsonFormatter, JsonlEventSink, MultiEventSink, configure_json_logging
from adapters.telemetry.sqlite import SqliteRunStore, open_read_only, percentile, summary
from application.pipeline import ParseStatementService
from application.ports import ParseOptions, ParseRequest

from .corpus_files import corpus_file, truth


@pytest.fixture
def seeded(tmp_path):
    """Three runs: straight-through CSV, fictional-bank CSV (not STP), and a failure."""
    db = tmp_path / "runs.db"
    runs = SqliteRunStore(db)
    svc = ParseStatementService(reader=FileReader(), store=MemoryArtifactStore(), banks=TomlBankRegistry(),
                                recipes=MemoryRecipeStore(), events=runs, recorder=runs)  # fmt: skip
    for name, data in (corpus_file("hb_export.csv"), corpus_file("usbank_mdy.csv")):
        svc.parse(ParseRequest(data=data, filename=name))
    svc.parse(ParseRequest(data=b"", filename="empty.csv"))
    runs.close()
    return db


@pytest.mark.req("REQ-24")
def test_runs_pages_events_and_kpis(seeded):
    with open_read_only(seeded) as c:
        assert c.execute("SELECT COUNT(*) FROM runs").fetchone()[0] == 3
        k = summary(c)
        assert k["jobs"] == 3
        assert k["straight_through_rate"] == pytest.approx(1 / 3, abs=1e-3)
        assert k["failure_rate"] == pytest.approx(1 / 3, abs=1e-3)
        assert k["transactions"] == len(truth("hb_export.csv")) + len(truth("usbank_mdy.csv"))
        assert k["p95_job_seconds"] is not None
        errors = [dict(r) for r in c.execute("SELECT error_code, jobs FROM v_errors")]
        assert errors == [{"error_code": "empty_file", "jobs": 1}]
        mix = {r["file_type"]: r["jobs"] for r in c.execute("SELECT * FROM v_input_mix")}
        assert mix["csv"] == 2
        events = [r[0] for r in c.execute("SELECT event FROM events")]
        assert events.count("job.finished") == 3
        assert "job.failed" in events
        meta = json.loads(c.execute("SELECT metadata_json FROM runs LIMIT 1").fetchone()[0])
        assert {"job_id", "run_id", "quality", "timings"} <= meta.keys()


@pytest.mark.req("REQ-24")
def test_read_only_connection_rejects_writes(seeded):
    with open_read_only(seeded) as c, pytest.raises(sqlite3.OperationalError):
        c.execute("DELETE FROM runs")


@pytest.mark.req("REQ-24")
def test_percentile():
    assert percentile([], 0.5) is None
    assert percentile([1, 2, 3, 4], 0.5) == 2.5
    assert percentile([5.0], 0.95) == 5.0


@pytest.mark.req("REQ-26")
def test_dashboard_pages(seeded):
    d = Dashboard(seeded)
    html = d.overview().decode()
    assert "Straight-through rate (north star)" in html
    assert "33.3%" in html
    assert "<svg" in html
    run_id = sqlite3.connect(seeded).execute("SELECT run_id FROM runs WHERE status='ok' LIMIT 1").fetchone()[0]
    detail = d.run(run_id).decode()
    assert "job.finished" in detail
    assert "Metadata" in detail
    assert "No run" in d.run("nope").decode()
    assert "failed" in d.runs("failed").decode()
    assert json.loads(d.metrics())["jobs"] == 3


@pytest.mark.req("REQ-26")
def test_dashboard_sql_is_read_only_and_escaped(seeded, tmp_path):
    d = Dashboard(seeded)
    ok = d.sql("SELECT filename FROM runs ORDER BY filename").decode()
    assert "hb_export.csv" in ok
    assert "3 row(s)" in ok
    assert "Only SELECT" in d.sql("DELETE FROM runs").decode()
    assert (
        "not authorized" in d.sql(f"WITH x AS (SELECT 1) SELECT * FROM x; ATTACH '{tmp_path}/o.db' AS o").decode()  # noqa: S608  # test input, not a real query
        or "one statement" in d.sql(f"SELECT 1; ATTACH '{tmp_path}/o.db' AS o").decode()
    )
    assert "<script>" not in d.sql("SELECT '<script>alert(1)</script>' AS x").decode()


@pytest.mark.req("REQ-26")
def test_dashboard_server_loopback_only(seeded):
    with pytest.raises(ValueError, match="only binds to loopback"):
        serve(seeded, host="0.0.0.0", port=0)  # noqa: S104  # the test asserts this host is refused
    server = serve(seeded, port=0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        port = server.server_address[1]
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/") as resp:  # lint-tests: ok loopback test server
            assert resp.status == 200
            assert "default-src 'none'" in resp.headers["Content-Security-Policy"]
        url = f"http://127.0.0.1:{port}/metrics.json"
        with urllib.request.urlopen(url) as resp:  # lint-tests: ok loopback test server
            assert json.loads(resp.read())["jobs"] == 3
    finally:
        server.shutdown()


@pytest.mark.req("REQ-26")
def test_dashboard_on_new_database(tmp_path):
    server = serve(tmp_path / "new.db", port=0)
    server.server_close()
    assert "No runs yet" in Dashboard(tmp_path / "new.db").overview().decode()


# ------------------------------------------------------------------ logs and stores


@pytest.mark.req("REQ-24")
def test_json_logging_and_sinks(tmp_path, caplog):
    log = tmp_path / "logs" / "ocr.jsonl"
    configure_json_logging(log)
    logger = logging.getLogger("ocr_reader")
    try:
        logger.info("job.finished", extra={"fields": {"job_id": "j1", "rows": 3}})
        line = json.loads(log.read_text().splitlines()[-1])
        assert line["event"] == "job.finished"
        assert line["job_id"] == "j1"
        assert line["level"] == "info"
    finally:
        for h in list(logger.handlers):
            if not isinstance(h, logging.NullHandler):
                logger.removeHandler(h)
    record = logging.LogRecord("ocr_reader", logging.ERROR, "", 0, "job.failed", None, None)
    assert json.loads(JsonFormatter().format(record))["level"] == "error"

    sink = JsonlEventSink(tmp_path / "events.jsonl")

    class Broken:
        def emit(self, event, **fields):
            raise RuntimeError("down")

    MultiEventSink(Broken(), sink).emit("x", job_id="j")  # a broken sink doesn't stop the others
    assert json.loads((tmp_path / "events.jsonl").read_text())["event"] == "x"


@pytest.mark.req("REQ-24")
def test_fs_stores_are_private_and_safe(tmp_path):
    store = FsArtifactStore(tmp_path / "out")
    path = store.save_bytes("job1", "raw/../../etc/passwd", b"x")
    assert path.startswith(str(tmp_path / "out" / "job1"))
    assert oct((tmp_path / "out" / "job1").stat().st_mode)[-3:] == "700"
    store.save_text("job1", "metadata.json", "{}")
    assert store.find_job("job1" + "0" * 48) is None
    assert store.find_job("job1") == "job1"
    store.append_run({"a": 1})
    assert (tmp_path / "out" / "runs.jsonl").stat().st_mode & 0o077 == 0
    assert safe_name("../../x\\y.csv") == "y.csv"
    assert safe_name("..") == "file"


@pytest.mark.req("REQ-24")
def test_recorder_failure_does_not_fail_job():
    class BadRecorder:
        def record_run(self, meta):
            raise RuntimeError("db locked")

    svc = ParseStatementService(reader=FileReader(), store=MemoryArtifactStore(), banks=TomlBankRegistry(),
                                recipes=MemoryRecipeStore(), recorder=BadRecorder())  # fmt: skip
    name, data = corpus_file("hb_export.csv")
    assert svc.parse(ParseRequest(data=data, filename=name, options=ParseOptions())).ok


@pytest.mark.req("REQ-24")
def test_old_database_is_upgraded_in_place(tmp_path):
    db = tmp_path / "old.db"
    old = sqlite3.connect(db)
    old.executescript(
        "CREATE TABLE runs (run_id TEXT PRIMARY KEY, job_id TEXT NOT NULL, created TEXT NOT NULL, status TEXT NOT NULL,"
        " straight_through INTEGER, total_s REAL, pages INTEGER, rows INTEGER, metadata_json TEXT);"
        "CREATE VIEW v_kpi AS SELECT COUNT(*) AS jobs FROM runs;"
    )
    old.close()
    SqliteRunStore(db).close()
    with open_read_only(db) as c:
        cols = {r[1] for r in c.execute("PRAGMA table_info(runs)")}
        assert {"data_verified", "bank_known", "date_flags"} <= cols
        assert "data_verified_rate" in dict(c.execute("SELECT * FROM v_kpi").fetchone())


@pytest.mark.req("REQ-24")
def test_kpis_split_data_verified_and_bank_known(seeded):
    with open_read_only(seeded) as c:
        k = summary(c)
    assert k["data_verified_rate"] == pytest.approx(2 / 3, abs=1e-3)  # both CSVs verified, the empty file not
    assert k["bank_known_rate"] == pytest.approx(1 / 3, abs=1e-3)


@pytest.mark.req("REQ-24")
def test_connection_pragmas(tmp_path):
    store = SqliteRunStore(tmp_path / "p.db")
    try:
        pragma = lambda n: store._conn.execute(f"PRAGMA {n}").fetchone()[0]  # noqa: E731
        assert pragma("busy_timeout") == 5000
        assert pragma("synchronous") == 1  # NORMAL
        assert pragma("foreign_keys") == 1
        assert pragma("journal_mode") == "wal"
    finally:
        store.close()


@pytest.mark.req("REQ-24")
def test_old_database_gains_token_trace_interface_columns(tmp_path):
    db = tmp_path / "old2.db"
    old = sqlite3.connect(db)
    old.execute(
        "CREATE TABLE runs (run_id TEXT PRIMARY KEY, job_id TEXT NOT NULL, created TEXT NOT NULL, status TEXT NOT NULL)"
    )
    old.close()
    SqliteRunStore(db).close()
    with open_read_only(db) as c:
        info = {r[1]: r[3] for r in c.execute("PRAGMA table_info(runs)")}
    for col in ("tokens_in", "tokens_out", "trace_id", "interface"):
        assert col in info
        assert info[col] == 0


@pytest.mark.req("REQ-24")
def test_record_run_stores_optional_metadata_with_defaults(tmp_path):
    store = SqliteRunStore(tmp_path / "m.db")
    base = {"job_id": "j", "created": "2026-01-01T00:00:00", "status": "ok",
            "input": {"filename": "a.csv", "file_type": "csv", "size_bytes": 1}}  # fmt: skip
    store.record_run({**base, "run_id": "r1"})
    store.record_run({**base, "run_id": "r2", "trace_id": "t-1", "interface": "api",
                      "models": {"tokens_in": 10, "tokens_out": 4}})  # fmt: skip
    store.close()
    with open_read_only(tmp_path / "m.db") as c:
        rows = {
            r["run_id"]: tuple(r)
            for r in c.execute("SELECT run_id, tokens_in, tokens_out, trace_id, interface FROM runs")
        }
    assert rows["r1"] == ("r1", None, None, None, None)
    assert rows["r2"] == ("r2", 10, 4, "t-1", "api")


# ------------------------------------------------------------------ log correlation and redaction

IBAN = "SE4550000000058398257466"
PAYEE = "ACME KONSULT AB"


@pytest.mark.req("REQ-24")
def test_json_log_lines_carry_run_id_and_trace_id(tmp_path, caplog):
    from adapters.telemetry.sinks import LoggingEventSink

    with caplog.at_level(logging.INFO, logger="ocr_reader"):
        LoggingEventSink().emit("job.started", run_id="r1", trace_id="t1")
        LoggingEventSink().emit("job.started", run_id="r2")
    first, second = (json.loads(JsonFormatter().format(r)) for r in caplog.records)
    assert first["run_id"] == "r1"
    assert first["trace_id"] == "t1"
    assert second["run_id"] == "r2"
    assert second["trace_id"] is None
    sink = JsonlEventSink(tmp_path / "e.jsonl")
    sink.emit("job.started", run_id="r3", trace_id="t3")
    sink.emit("job.started", run_id="r4")
    lines = [json.loads(x) for x in (tmp_path / "e.jsonl").read_text().splitlines()]
    assert (lines[0]["run_id"], lines[0]["trace_id"]) == ("r3", "t3")
    assert lines[1]["trace_id"] is None


@pytest.mark.req("REQ-24")
def test_logs_redact_ibans_account_numbers_and_payees_by_default(tmp_path, caplog):
    from adapters.telemetry.sinks import LoggingEventSink

    fields = {"run_id": "r1", "error": f"bad row for {IBAN} acct 1234567890123", "payee": PAYEE}
    with caplog.at_level(logging.INFO, logger="ocr_reader"):
        LoggingEventSink().emit("job.failed", **fields)
    out = JsonFormatter().format(caplog.records[0])
    JsonlEventSink(tmp_path / "e.jsonl").emit("job.failed", **fields)
    for text in (out, (tmp_path / "e.jsonl").read_text()):
        assert IBAN not in text
        assert "1234567890123" not in text
        assert PAYEE not in text
        assert "r1" in text
        assert "SE0000" in text
    raw = JsonlEventSink(tmp_path / "raw.jsonl", redact=False)
    raw.emit("job.failed", **fields)
    assert PAYEE in (tmp_path / "raw.jsonl").read_text()


@pytest.mark.req("REQ-24")
def test_trace_filename_and_host_logging_fields_are_redacted(caplog):
    from adapters.telemetry.sinks import LoggingEventSink, redact_fields

    fields = {"trace": f"ValueError: cell {IBAN}", "filename": f"{IBAN}.pdf", "payee": PAYEE}
    assert IBAN not in str(redact_fields(fields))
    with caplog.at_level(logging.INFO, logger="ocr_reader"):
        LoggingEventSink().emit("job.failed", **fields)
    assert IBAN not in str(caplog.records[0].fields)
    assert PAYEE not in str(caplog.records[0].fields)
    assert PAYEE not in JsonFormatter().format(caplog.records[0])
    assert redact_fields(redact_fields(fields)) == redact_fields(fields)  # idempotent


@pytest.mark.req("REQ-24")
def test_runs_db_redacts_by_default_and_keeps_ids(tmp_path):
    def meta():
        return {"run_id": "abc1234567890def", "job_id": "j1", "created": "now", "status": "failed",
                "trace_id": "t-9", "input": {"filename": "a.csv", "file_type": "csv", "size_bytes": 1},
                "error": f"iban {IBAN}", "counterparty": PAYEE}  # fmt: skip

    for redact, tag in ((True, "a"), (False, "b")):
        store = SqliteRunStore(tmp_path / f"{tag}.db", **({} if redact else {"redact": False}))
        store.emit("job.failed", run_id="r1", job_id="j1", payee=PAYEE, error=IBAN)
        store.record_run(meta())
        store.close()
        with open_read_only(tmp_path / f"{tag}.db") as c:
            blob = (
                json.dumps([list(r) for r in c.execute("SELECT fields_json FROM events")])
                + c.execute("SELECT metadata_json FROM runs").fetchone()[0]
            )
            run = c.execute("SELECT run_id, trace_id FROM runs").fetchone()
        assert tuple(run) == ("abc1234567890def", "t-9")
        assert (IBAN in blob or PAYEE in blob) is (not redact)


@pytest.mark.req("REQ-24")
def test_every_event_line_carries_the_request_trace_id(tmp_path):
    path = tmp_path / "events.jsonl"
    svc = ParseStatementService(reader=FileReader(), store=MemoryArtifactStore(), banks=TomlBankRegistry(),
                                recipes=MemoryRecipeStore(), events=JsonlEventSink(path))  # fmt: skip
    name, data = corpus_file("hb_export.csv")
    svc.parse(ParseRequest(data=data, filename=name, trace_id="t1", options=ParseOptions(use_cache=True)))
    lines = [json.loads(x) for x in path.read_text().splitlines()]
    assert {"job.started", "job.finished"} <= {x["event"] for x in lines}
    assert [x["event"] for x in lines if x["trace_id"] != "t1"] == []
    svc.parse(ParseRequest(data=data, filename=name, trace_id="t2", options=ParseOptions(use_cache=True)))  # cache hit
    cached = [json.loads(x) for x in path.read_text().splitlines()][len(lines) :]
    assert [x["event"] for x in cached] == ["job.cached"]
    assert cached[0]["trace_id"] == "t2"


@pytest.mark.req("REQ-24")
def test_json_logging_goes_to_stdout(capsys):
    logger = logging.getLogger("ocr_reader")
    configure_json_logging()
    try:
        logger.info("job.started", extra={"fields": {"run_id": "r1", "trace_id": "t1"}})
    finally:
        for h in list(logger.handlers):
            if not isinstance(h, logging.NullHandler):
                logger.removeHandler(h)
    out = capsys.readouterr()
    assert json.loads(out.out.splitlines()[-1])["trace_id"] == "t1"
    assert out.err == ""


def _lock_db(path):
    """A second connection holding the write lock, as a stuck dashboard/exporter would."""
    other = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
    other.execute("BEGIN IMMEDIATE")
    return other


@pytest.mark.req("REQ-24")
def test_async_store_emit_does_not_block_on_locked_db_and_flushes_on_close(tmp_path):
    import time

    from adapters.telemetry.sqlite import AsyncRunStore

    db = tmp_path / "async.db"
    store = AsyncRunStore(SqliteRunStore(db))
    other = _lock_db(db)
    t0 = time.monotonic()
    for i in range(20):
        store.emit("stage.done", run_id=f"r{i}", n=i)
    assert time.monotonic() - t0 < 1.0  # sync writes would wait out busy_timeout (5 s) on the first event
    other.execute("ROLLBACK")
    other.close()
    store.close()
    with open_read_only(db) as c:
        assert c.execute("SELECT COUNT(*) FROM events").fetchone()[0] == 20


@pytest.mark.req("REQ-24")
def test_async_store_drops_and_counts_on_overflow(tmp_path):
    import time

    from adapters.telemetry.sqlite import AsyncRunStore

    db = tmp_path / "overflow.db"
    store = AsyncRunStore(SqliteRunStore(db), maxsize=2)
    other = _lock_db(db)
    for i in range(10):
        store.emit("e", run_id=f"r{i}")
    time.sleep(0.05)  # lint-tests: ok lets the writer meet the locked database
    other.execute("ROLLBACK")
    other.close()
    store.close()
    with open_read_only(db) as c:
        assert c.execute("SELECT COUNT(*) FROM events").fetchone()[0] < 10


@pytest.mark.req("REQ-24")
def test_async_store_record_run_is_flushed_and_close_is_idempotent(tmp_path):
    from adapters.telemetry.sqlite import AsyncRunStore

    db = tmp_path / "rr.db"
    store = AsyncRunStore(SqliteRunStore(db))
    svc = ParseStatementService(reader=FileReader(), store=MemoryArtifactStore(), banks=TomlBankRegistry(),
                                recipes=MemoryRecipeStore(), events=store, recorder=store)  # fmt: skip
    name, data = corpus_file("hb_export.csv")
    assert svc.parse(ParseRequest(data=data, filename=name)).ok
    store.close()
    store.close()
    store.emit("late")  # after close: dropped silently, never raises
    with open_read_only(db) as c:
        assert c.execute("SELECT COUNT(*) FROM runs").fetchone()[0] == 1
        assert c.execute("SELECT COUNT(*) FROM events").fetchone()[0] > 0


@pytest.mark.req("REQ-24")
def test_get_run_sees_the_run_immediately_after_parse(tmp_path, monkeypatch):
    import time

    from ocr_reader import ReaderConfig
    from wiring import build_service

    real = SqliteRunStore.record_run

    def slow(self, meta):  # a busy disk: the writer lags behind parse
        time.sleep(0.005)  # lint-tests: ok a slow disk is the condition under test
        real(self, meta)

    monkeypatch.setattr(SqliteRunStore, "record_run", slow)
    name, data = corpus_file("hb_export.csv")
    with build_service(ReaderConfig(out_dir=tmp_path / "out")) as svc:
        for _ in range(12):
            res = svc.parse(ParseRequest(data=data, filename=name))
            run = svc.get_run(res.metadata.run_id)  # no sleep: the async writer must not leave a gap
            assert run is not None
            assert run["run_id"] == res.metadata.run_id


@pytest.mark.req("REQ-24")
def test_runs_db_redacts_filename_and_review_reasons(tmp_path):
    meta = {"run_id": "abc1234567890def", "job_id": "j1", "created": "now", "status": "failed",
            "input": {"filename": f"{IBAN}.csv", "file_type": "csv", "size_bytes": 1},
            "quality": {"review_reasons": [f"parse error for iban {IBAN}"]}}  # fmt: skip
    for redact, tag in ((True, "a"), (False, "b")):
        store = SqliteRunStore(tmp_path / f"{tag}.db", **({} if redact else {"redact": False}))
        store.record_run(meta)
        store.close()
        with open_read_only(tmp_path / f"{tag}.db") as c:
            blob = "|".join(c.execute("SELECT filename, review_reasons FROM runs").fetchone())
        assert (IBAN in blob) is (not redact)


@pytest.mark.req("REQ-26")
def test_needs_review_run_moves_kpi_daily_and_dashboard_filter(seeded):
    with sqlite3.connect(seeded) as c:
        c.execute(
            "UPDATE runs SET status = 'needs_review' "
            "WHERE run_id = (SELECT run_id FROM runs WHERE status = 'ok' LIMIT 1)"
        )
    with open_read_only(seeded) as c:
        assert summary(c)["needs_review_rate"] == pytest.approx(1 / 3, abs=1e-3)
        assert sum(r["needs_review"] for r in c.execute("SELECT * FROM v_daily")) == 1
    d = Dashboard(seeded)
    listed = d.runs("needs_review").decode()
    assert '<option value="needs_review" selected>' in listed
    assert "hb_export.csv" in listed
    assert "needs_review" in d.overview().decode()
    assert "partial" not in listed + d.overview().decode()
