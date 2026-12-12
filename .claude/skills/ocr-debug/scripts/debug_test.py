"""debug.py: one run's summary and events, the event log filter and server log tail, on a temp out folder."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

from adapters.telemetry.sqlite import SqliteRunStore

spec = importlib.util.spec_from_file_location("ocr_debug", Path(__file__).resolve().parent / "debug.py")
assert spec
assert spec.loader
ocr_debug = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ocr_debug)

META = {
    "job_id": "job1",
    "run_id": "run1",
    "status": "failed",
    "error_code": "no_table_found",
    "input": {"filename": "a.csv", "file_type": "csv", "pages": 1},
    "quality": {"rows": 0, "gates": [{"name": "rows_found", "passed": False, "applicable": True}]},
    "timings": {"total_s": 0.01, "stages": {"read": 0.001}},
    "agent_actions": [],
}


@pytest.fixture
def out(tmp_path: Path) -> Path:
    job = tmp_path / "job1"
    job.mkdir()
    (job / "metadata.json").write_text(json.dumps(META))
    events = [
        {"ts": "t1", "event": "job.started", "run_id": "run1", "filename": "a.csv"},
        {"ts": "t2", "event": "job.failed", "run_id": "run1", "error_code": "no_table_found"},
        {"ts": "t3", "event": "job.started", "run_id": "other"},
    ]
    (tmp_path / "events.jsonl").write_text("\n".join(json.dumps(e) for e in events) + "\nnot json\n")
    return tmp_path


@pytest.mark.req("REQ-31")
def test_run_prints_summary_files_and_its_events(out: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert ocr_debug.main(["--out", str(out), "run"]) == 0
    text = capsys.readouterr().out
    assert "error_code=no_table_found" in text
    assert "failed_gates=rows_found" in text
    assert "metadata.json" in text
    assert "## events (2)" in text


@pytest.mark.req("REQ-31")
def test_run_by_run_id(out: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert ocr_debug.main(["--out", str(out), "run", "run1"]) == 0
    assert "job        job1" in capsys.readouterr().out


@pytest.mark.req("REQ-31")
def test_missing_job_exits_1(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert ocr_debug.main(["--out", str(tmp_path), "run"]) == 1
    assert "No job" in capsys.readouterr().out


@pytest.mark.req("REQ-31")
def test_logs_filters_by_event(out: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert ocr_debug.main(["--out", str(out), "logs", "--event", "job.failed"]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert len(lines) == 1
    assert "job.failed" in lines[0]


@pytest.mark.req("REQ-31")
def test_server_log_tail_and_missing_log(out: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert ocr_debug.main(["--out", str(out), "logs", "--server", "api"]) == 1
    (out / "run").mkdir()
    (out / "run" / "api.log").write_text("one\ntwo\nthree\n")
    capsys.readouterr()
    assert ocr_debug.main(["--out", str(out), "logs", "--server", "api", "-n", "2"]) == 0
    assert capsys.readouterr().out.splitlines() == ["two", "three"]


@pytest.fixture
def db(out: Path) -> Path:
    store = SqliteRunStore(out / "ocr-reader.db")
    for i in range(5):
        store.emit("job.started", run_id=f"r{i}", job_id="j", trace_id="t")
    store.emit("job.started", run_id="run1", job_id="job1", filename="secret.csv")
    store.emit("stage.started", run_id="run1", job_id="job1", stage="read")
    store.emit("job.failed", run_id="run1", job_id="job1", error_code="no_table_found", error="secret text")
    store._conn.execute(
        "INSERT INTO runs (run_id, job_id, created, status, error_code, file_type, filename, metadata_json)"
        " VALUES ('run1', 'job1', datetime('now'), 'failed', 'no_table_found', 'csv', 'secret.csv', ?)",
        (json.dumps(META),),
    )
    store._conn.commit()
    store.close()
    return out


def run(out: Path, *args: str) -> int:
    return ocr_debug.main(["--out", str(out), *args])


@pytest.mark.req("REQ-31")
def test_logs_page_the_database(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(db, "logs", "--event", "job.*", "-n", "2", "--json") == 0
    got = capsys.readouterr()
    assert [json.loads(line)["id"] for line in got.out.splitlines()] == [6, 8]
    assert "--before 6" in got.err
    assert run(db, "logs", "--before", "6", "-n", "2", "--json") == 0
    assert [json.loads(line)["id"] for line in capsys.readouterr().out.splitlines()] == [4, 5]


@pytest.mark.req("REQ-31")
def test_logs_filters(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(db, "logs", "--level", "error", "--run", "run1", "--since", "2020-01-01", "--since", "nope") == 0
    got = capsys.readouterr()
    assert "job.failed" in got.out
    assert len(got.out.splitlines()) == 1
    assert "Ignored since" in got.err


@pytest.mark.req("REQ-31")
def test_logs_fall_back_to_the_event_file(out: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(out, "logs", "--event", "job.*", "--run", "run1") == 0
    assert len(capsys.readouterr().out.splitlines()) == 2
    assert run(out, "logs", "--level", "error") == 1


@pytest.mark.req("REQ-31")
def test_progress(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(db, "progress") == 0
    text = capsys.readouterr().out
    assert len(text.splitlines()) == 5
    assert text.startswith("running  run r4  read")
    assert run(db, "progress", "--json") == 0
    assert json.loads(capsys.readouterr().out)[0]["state"] == "running"


@pytest.mark.req("REQ-31")
@pytest.mark.parametrize("ident", [[], ["run1"], ["job1"]])
def test_diagnose_names_the_cause_without_content(
    db: Path, capsys: pytest.CaptureFixture[str], ident: list[str]
) -> None:
    assert run(db, "diagnose", *ident) == 0
    text = capsys.readouterr().out
    assert "error      no_table_found: " in text
    assert "stage      read" in text
    assert "gates      rows_found" in text
    assert "job1/metadata.json" in text
    assert "secret" not in text


@pytest.mark.req("REQ-31")
def test_insights(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(db, "insights") == 0
    assert "top-errors" in capsys.readouterr().out
    assert run(db, "insights", "top-errors") == 0
    assert "| no_table_found | csv | 1 |" in capsys.readouterr().out
    assert run(db, "insights", "--all") == 0
    text = capsys.readouterr().out
    assert "## stalled-jobs" in text
    assert "secret" not in text
    assert run(db, "insights", "top-errors", "--json", "--days", "1") == 0
    assert json.loads(capsys.readouterr().out)["top-errors"][0]["runs"] == 1


@pytest.mark.req("REQ-31")
@pytest.mark.parametrize("args", [["insights", "nope"], ["diagnose", "nope"]])
def test_unknown_names_exit_1(db: Path, args: list[str]) -> None:
    assert run(db, *args) == 1


@pytest.mark.req("REQ-31")
@pytest.mark.parametrize("cmd", ["progress", "diagnose"])
def test_no_database_is_told(tmp_path: Path, cmd: str) -> None:
    with pytest.raises(SystemExit, match="No database"):
        run(tmp_path, cmd)


@pytest.mark.req("REQ-31")
def test_a_broken_database_exits_1(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (tmp_path / "ocr-reader.db").write_text("no database")
    assert run(tmp_path, "progress") == 1
    assert "Cannot read" in capsys.readouterr().err


@pytest.mark.req("REQ-31")
@pytest.mark.parametrize("n", ["0", "-3", "99999", "x"])
def test_line_count_is_checked(db: Path, n: str) -> None:
    with pytest.raises(SystemExit):
        run(db, "logs", "-n", n)


@pytest.mark.req("REQ-31")
def test_control_characters_never_reach_the_terminal(out: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (out / "events.jsonl").write_text(
        json.dumps({"event": "job.started", "run_id": "run1", "filename": "a\x1b]0;x\x07"})
    )
    (out / "run").mkdir()
    (out / "run" / "api.log").write_text("b\x1b[2Jc")
    (out / "job1" / "metadata.json").write_text(json.dumps(META | {"error": "\x1b[2J"}))
    for args in (["logs"], ["logs", "--json"], ["run"], ["logs", "--server", "api"]):
        assert run(out, *args) == 0
        text = capsys.readouterr().out
        assert text
        assert "\x1b" not in text
        assert "\x07" not in text


@pytest.mark.req("REQ-31")
def test_an_event_id_that_is_too_large_is_refused(db: Path) -> None:
    with pytest.raises(SystemExit):
        run(db, "logs", "--before", str(2**63))


@pytest.mark.req("REQ-31")
def test_previous_server_log(out: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (out / "run").mkdir()
    (out / "run" / "api.log").write_text("now")
    assert run(out, "logs", "--server", "api", "--previous") == 0
    assert capsys.readouterr().out == "now\n"
    (out / "run" / "api.log.1").write_text("before")
    assert run(out, "logs", "--server", "api", "--previous") == 0
    assert capsys.readouterr().out == "before\n"
