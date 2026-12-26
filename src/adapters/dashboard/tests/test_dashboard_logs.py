from __future__ import annotations

import json
import sqlite3
import threading
import urllib.error
import urllib.request
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from urllib.parse import quote

import pytest

from adapters.dashboard import Dashboard, metrics, serve, tips
from adapters.dashboard.views.cells import MAX_SAFE_INTEGER, grid, to_json
from adapters.dashboard.views.events import MAX_SUMMARY, pretty, readable, summary_of
from adapters.dashboard.views.jobs import duration
from adapters.dashboard.views.listings import logs
from adapters.dashboard.views.run import UnknownRun
from adapters.telemetry.event_log import EventFilter
from adapters.telemetry.queries import MAX_FILTER_CHARS
from adapters.telemetry.run_log import RunFilter
from adapters.telemetry.sqlite import SqliteRunStore

EVIL = "<script>alert('x')</script>"


@pytest.fixture
def store(tmp_path: Path) -> Iterator[SqliteRunStore]:
    s = SqliteRunStore(tmp_path / "x.db")
    yield s
    s.close()


@pytest.fixture
def dash(store: SqliteRunStore) -> Dashboard:
    return Dashboard(store.path)


def links(data: dict[str, Any]) -> dict[str, str | None]:
    return {link["label"]: link["href"] for link in data["pager"]}


def filters(data: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {field["name"]: field for field in data["filters"]}


def names(table: dict[str, Any]) -> list[str]:
    return [column["name"] for column in table["columns"]]


def add_runs(store: SqliteRunStore, n: int) -> None:
    for i in range(n):
        store._conn.execute(
            "INSERT INTO runs (run_id, job_id, created, status, bank) VALUES (?, 'j', ?, 'ok', 'SEB')",
            (f"run{i:03}", f"2026-01-01T00:{i // 60:02}:{i % 60:02}Z"),
        )
    store._conn.commit()


@pytest.mark.req("REQ-26")
def test_pager_links_keep_the_filters(store, dash):
    for _ in range(60):
        store.emit("job.started", run_id="r1")
    first = json.loads(dash.logs(query={"run": "r1", "level": "info", "size": "25"}))
    assert [link["label"] for link in first["pager"]] == ["Newest", "Newer", "Older"]
    assert links(first) == {
        "Newest": None,
        "Newer": None,
        "Older": "/logs?level=info&run=r1&size=25&before=36",
    }
    assert first["note"] == "25 event(s) on this page"
    second = links(json.loads(dash.logs(query={"run": "r1", "size": "25", "before": "36"})))
    assert second["Newer"] == "/logs?run=r1&size=25&after=35"
    assert second["Newest"] == "/logs?run=r1&size=25"


@pytest.mark.req("REQ-26")
def test_the_form_keeps_what_was_asked(store, dash):
    store.emit("job.started")
    asked = {"level": "error", "event": "job.*", "text": 'a"b', "since": "2026-01-02", "until": "2026-01-03"}
    found = filters(json.loads(dash.logs(query=asked)))
    assert list(found) == ["level", "event", "run", "job", "trace", "text", "since", "until", "size"]
    assert {name: found[name]["value"] for name in asked} == asked | {
        "since": "2026-01-02T00:00",
        "until": "2026-01-03T23:59",
    }
    assert found["level"]["choices"] == ["info", "warning", "error", "critical"]
    assert found["event"]["choices"] == ["job.started"]
    assert found["size"]["choices"] == ["25", "50", "100", "200"]
    assert {name: field["kind"] for name, field in found.items() if field["kind"] != "text"} == {
        "level": "choice", "event": "suggest", "since": "time", "until": "time", "size": "choice",
    }  # fmt: skip
    assert [name for name, field in found.items() if field["any"]] == ["level"]


@pytest.mark.req("REQ-26")
def test_the_run_filters_offer_what_is_stored(store, dash):
    add_runs(store, 1)
    found = filters(json.loads(dash.runs()))
    closed = ["status", "bank", "file_type", "error_code", "interface"]
    assert list(found) == [*closed, "text", "since", "until", "size"]
    assert [name for name, field in found.items() if field["any"]] == closed
    assert found["bank"]["choices"] == ["SEB"]
    assert found["file_type"]["label"] == "File type"


@pytest.mark.req("REQ-26")
@pytest.mark.parametrize(
    "bad",
    [{"before": "x"}, {"after": "-1"}, {"before": "9" * 40}, {"before": "²"}, {"since": "soon"}, {"level": "loud"}],
)
def test_a_bad_filter_is_ignored_and_told(store, dash, bad):
    store.emit("job.started")
    data = json.loads(dash.logs(query=bad))
    (note,) = data["ignored"]
    assert note.startswith(f"{next(iter(bad))}: not ")
    assert [e["event"] for e in data["events"]] == ["job.started"]


@pytest.mark.req("REQ-26")
@pytest.mark.parametrize("value", ["{attrs}", "{value}", "{0}"])
def test_a_filter_value_is_never_a_place_to_fill_in(dash, value):
    bank = filters(json.loads(dash.runs(query={"bank": value})))["bank"]
    assert (bank["value"], bank["choices"]) == (value, [value])


@pytest.mark.req("REQ-26")
def test_everything_from_the_log_stays_data(store, dash):
    store.emit(f"log.{EVIL}", level=EVIL, run_id=EVIL, job_id=EVIL, message=EVIL, **{EVIL: [EVIL]})
    store.emit("job.started", run_id=EVIL, filename=EVIL)
    event = json.loads(dash.logs())["events"][1]
    assert (event["event"], event["level"], event["run_id"], event["job_id"]) == (f"log.{EVIL}", EVIL, EVIL, EVIL)
    assert json.loads(event["fields"])[EVIL] == [EVIL]
    asked = json.loads(dash.runs(query=dict.fromkeys(RunFilter.names(), EVIL)))
    assert filters(asked)["text"]["value"] == EVIL
    assert json.loads(dash.run(EVIL))["run_id"] == EVIL
    assert json.loads(dash.progress())["jobs"][0]["filename"] == EVIL
    assert json.loads(dash.overview())["jobs"][0]["filename"] == EVIL


@pytest.mark.req("REQ-26")
def test_each_event_has_all_its_details(store, dash):
    store.emit("page.failed", run_id="r1", job_id="j1", error="line one\nline two", page=3, ok=None)
    (event,) = json.loads(dash.logs())["events"]
    assert (event["id"], event["event"], event["run_id"], event["job_id"]) == (1, "page.failed", "r1", "j1")
    assert '"page": 3' in event["fields"]
    assert "\n    line one\n    line two" in event["fields"]
    assert event["summary"] == "error=line one line two page=3"


@pytest.mark.req("REQ-26")
@pytest.mark.parametrize("level", ["info", "warning", "error", "critical"])
def test_each_level_is_shown_and_can_be_filtered(store, dash, level):
    for name in ("info", "warning", "error", "critical"):
        store.emit("log.x", level=name)
    assert [e["level"] for e in json.loads(dash.logs(level))["events"]] == [level]


@pytest.mark.req("REQ-26")
def test_a_search_that_takes_too_long_is_told(store, monkeypatch):
    def slow(*args, **kwargs):
        raise sqlite3.OperationalError("interrupted")

    monkeypatch.setattr("adapters.dashboard.views.listings.event_page", slow)
    monkeypatch.setattr("adapters.dashboard.views.listings.run_page", slow)
    dash = Dashboard(store.path)
    log, runs = json.loads(dash.logs()), json.loads(dash.runs(query={"bank": "SEB"}))
    assert (log["slow"], log["events"], log["pager"], log["note"]) == (True, [], [], "")
    assert (runs["slow"], runs["table"]["rows"], runs["pager"], runs["note"]) == (True, [], [], "")
    assert filters(runs)["bank"]["value"] == "SEB"


@pytest.mark.req("REQ-26")
def test_a_search_in_time_is_not_slow(dash):
    assert [json.loads(page)["slow"] for page in (dash.logs(), dash.runs())] == [False, False]


@pytest.mark.req("REQ-26")
def test_another_database_error_is_not_hidden(store):
    store._conn.execute("DROP TABLE events")
    with pytest.raises(sqlite3.OperationalError, match="no such table"):
        logs(store._conn, {})


@pytest.mark.req("REQ-26")
def test_summary_is_one_short_line():
    assert summary_of('{"a": 1, "trace_id": "t", "b": null, "c": "x\\ny"}') == "a=1 c=x y"
    assert len(summary_of(json.dumps({"a": "x" * 500}))) == MAX_SUMMARY + 1
    assert summary_of("not json") == "not json"
    assert summary_of(None) == ""


@pytest.mark.req("REQ-26")
def test_a_long_filter_value_is_cut():
    assert len(EventFilter.of({"text": "x" * 5000})[0].text) == MAX_FILTER_CHARS


@pytest.mark.req("REQ-26")
def test_the_readable_text_is_json_for_each_kind_of_value():
    value = {"s": "ä<", "n": 1.5, "t": True, "z": None, "e": {}, "l": [1, []]}
    text = readable(json.dumps(value))
    assert json.loads(text) == value
    assert '\n  "s": "ä<",\n' in text
    assert readable('{"a": {"b": "x\\ny"}}') == '{\n  "a": {\n    "b": \n      x\n      y\n  }\n}'


@pytest.mark.req("REQ-26")
@pytest.mark.parametrize("text", ["{", "[" * 100_000, EVIL])
def test_text_that_is_no_json_is_shown_as_it_is(text):
    assert readable(text) == text
    assert pretty(text) == text


@pytest.mark.req("REQ-26")
def test_a_cell_is_always_valid_json_for_a_browser():
    odd = [float("inf"), float("-inf"), float("nan"), b"\x00", MAX_SAFE_INTEGER + 1, -MAX_SAFE_INTEGER - 1, {"a": 1}]
    good = [None, True, "x", 1.5, MAX_SAFE_INTEGER]
    data = json.loads(to_json(grid(["seconds", "other"], [odd, good])))
    assert data["rows"] == [[str(value) for value in odd], good]
    assert [bool(column["help"]) for column in data["columns"]] == [True, False]


@pytest.mark.req("REQ-26")
def test_odd_numbers_of_a_page_event_break_nothing(store, dash):
    store.emit("job.started", run_id="r1", filename=7)
    store.emit("stage.started", run_id="r1", stage="extract")
    store.emit("page.started", run_id="r1", page=2, pages_done=1, pages_total=2)
    store._conn.execute(
        "UPDATE events SET fields_json = replace(fields_json, '\"pages_total\": 2', '\"pages_total\": 1e999')"
    )
    store._conn.commit()
    (job,) = json.loads(dash.progress())["jobs"]
    assert (job["filename"], job["pages_done"], job["pages_total"]) == ("7", 1, None)


@pytest.mark.req("REQ-26")
def test_the_sql_page_shows_any_value(dash):
    data = json.loads(dash.sql("SELECT 9007199254740993 AS big, 9e999 AS inf, x'00' AS raw, NULL AS none, 1 AS one"))
    assert data["table"]["rows"] == [["9007199254740993", "inf", "b'\\x00'", None, 1]]


@pytest.mark.req("REQ-26")
def test_runs_are_paged_with_their_filters(store, dash):
    add_runs(store, 60)
    data = json.loads(dash.runs(query={"bank": "SEB", "size": "25", "page": "2"}))
    assert data["note"] == "Page 2 of 3, 60 run(s)"
    assert links(data) == {"Previous": "/runs?bank=SEB&size=25&page=1", "Next": "/runs?bank=SEB&size=25&page=3"}
    assert len(data["table"]["rows"]) == 25
    assert links(json.loads(dash.runs())) == {"Previous": None, "Next": "/runs?size=50&page=2"}
    assert json.loads(dash.runs(query={"page": "two"}))["ignored"] == ["page: not a number"]


@pytest.mark.req("REQ-26")
def test_progress_shows_the_page_being_read(store, dash):
    store.emit("job.started", run_id="r1", filename="a.pdf")
    store.emit("stage.started", run_id="r1", stage="extract")
    store.emit("page.started", run_id="r1", page=2, pages_done=1, pages_total=4)
    store.emit("page.reread", run_id="r1", page=2, reading="retry")
    (job,) = json.loads(dash.progress())["jobs"]
    assert (job["pages_done"], job["pages_total"], job["fraction"]) == (1, 4, 0.25)
    assert (job["filename"], job["stage"], job["now"], job["state"]) == ("a.pdf", "extract", "page 2, retry", "running")
    assert job["elapsed"].endswith(" s")
    assert json.loads(dash.progress_json())["jobs"][0]["fraction"] == 0.25
    assert json.loads(dash.overview())["jobs"][0]["filename"] == "a.pdf"
    run = json.loads(dash.run("r1"))
    assert (run["finished"], run["metadata"], run["jobs"][0]["run_id"]) == (False, "", "r1")
    assert run["logs"] == "/logs?run=r1"
    assert next(e["event"] for e in run["events"]) == "job.started"


@pytest.mark.req("REQ-26")
def test_no_progress(dash):
    data = json.loads(dash.progress())
    assert (data["jobs"], data["finished"]["rows"], data["said"]) == ([], [], None)
    assert json.loads(dash.progress_json()) == {"jobs": []}


@pytest.mark.req("REQ-26")
def test_duration():
    assert (duration(5.9), duration(125)) == ("5 s", "2 min 5 s")


@pytest.mark.req("REQ-26")
def test_the_overview_shows_the_main_numbers_in_order(dash):
    tiles = json.loads(dash.overview())["tiles"]
    assert [t["name"] for t in tiles] == [
        "Straight-through rate (north star)", "Data verified", "Bank identified", "Jobs", "Failure rate",
        "p95 job time (s)",
    ]  # fmt: skip
    assert tiles[0]["value"] == "\N{EN DASH}"
    assert all(t["detail"] for t in tiles)


@pytest.mark.req("REQ-26")
def test_each_number_is_on_one_page_and_each_table_on_metrics(store, dash):
    add_runs(store, 1)
    data = json.loads(dash.metric_tables())
    shown = [t["name"] for t in json.loads(dash.overview())["tiles"]]
    shown += [t["name"] for group in data["groups"] for t in group["tiles"]]
    assert sorted(shown) == sorted(t.label for t in metrics.TILES)
    assert all(group["help"] and len(group["tiles"]) <= 6 for group in data["groups"])
    assert len({group["name"] for group in data["groups"]}) == len(data["groups"])
    assert [t["title"] for t in data["tables"]] == [*(c.title for c in metrics.CARDS), "Daily results"]
    daily = data["tables"][-1]["table"]
    assert dict(zip(names(daily), daily["rows"][0], strict=True))["jobs"] == 1


@pytest.mark.req("REQ-26")
def test_the_overview_has_the_last_days_and_runs(store, dash):
    for day in range(1, 21):
        store._conn.execute(
            "INSERT INTO runs (run_id, job_id, created, status, straight_through) VALUES (?, 'j', ?, 'ok', ?)",
            (f"r{day}", f"2026-01-{day:02}T00:00:00Z", day % 2),
        )
    store._conn.commit()
    data = json.loads(dash.overview())
    assert [d["day"] for d in data["days"]] == [f"2026-01-{day:02}" for day in range(7, 21)]
    assert data["days"][-1] == {"day": "2026-01-20", "jobs": 1, "straight_through_rate": 0}
    assert [row[0] for row in data["recent"]["rows"]] == [f"r{day}" for day in range(20, 10, -1)]


@pytest.mark.req("REQ-26")
def test_help_texts_are_there_and_short():
    texts = [t.tip for t in (*metrics.TILES, *metrics.CARDS)]
    texts += [metrics.DAILY_TIP]
    for group in (tips.KINDS, tips.COLUMNS, tips.LOG_FILTERS, tips.RUN_FILTERS):
        texts += group.values()
    assert all(1 <= len(t) <= tips.MAX_TIP for t in texts)
    assert set(tips.LOG_FILTERS) == {*EventFilter.names(), "size"}
    assert set(tips.RUN_FILTERS) == {*RunFilter.names(), "size"}


@pytest.mark.req("REQ-26")
def test_each_column_of_the_log_and_run_lists_has_a_help_text(store, dash):
    add_runs(store, 1)
    store.emit("job.started", run_id="r1")
    data = json.loads(dash.logs()), json.loads(dash.runs())
    assert all(field["help"] for page in data for field in page["filters"])
    for table in (data[1]["table"], json.loads(dash.progress())["finished"]):
        assert table["columns"]
        assert all(column["help"] for column in table["columns"])


@pytest.mark.req("REQ-26")
def test_a_run_that_is_not_there_is_unknown(store, dash):
    store.emit("job.started", run_id="r1")
    for run_id in ("nope", ""):
        with pytest.raises(UnknownRun):
            dash.run(run_id)


def fetch(port: int, path: str) -> tuple[int, dict[str, Any]]:
    url = f"http://127.0.0.1:{port}{path}"
    try:
        with urllib.request.urlopen(url) as resp:  # lint-tests: ok loopback test server
            assert resp.headers["Content-Type"] == "application/json; charset=utf-8"
            assert resp.headers["X-Content-Type-Options"] == "nosniff"
            assert "default-src 'none'" in resp.headers["Content-Security-Policy"]
            return resp.status, json.loads(resp.read())
    except urllib.error.HTTPError as err:
        return err.code, json.loads(err.read())


@pytest.mark.req("REQ-26")
def test_pages_over_http(store):
    odd = "a/b ?ä#%2F<script>"
    store.emit("job.started", run_id="r1")
    store.emit("job.started", run_id=odd)
    server = serve(store.path, port=0)
    threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()
    port = server.server_address[1]
    try:
        log = fetch(port, "/api/logs?level=info&text=%25%27&before=abc")[1]
        assert (log["events"], filters(log)["text"]["value"]) == ([], "%'")
        assert fetch(port, "/api/runs?page=-1&since=x")[1]["ignored"] == [
            "since: not a day or time",
            "page: not a number",
        ]
        for path in ("/api/overview", "/api/progress", "/api/metrics", "/progress.json", "/metrics.json", "/health"):
            assert fetch(port, path)[0] == 200
        assert fetch(port, "/api/sql?q=SELECT+1+AS+one")[1]["table"]["rows"] == [[1]]
        assert fetch(port, f"/api/run/{quote(odd, safe='')}")[1]["run_id"] == odd
        assert fetch(port, "/api/run/nope")[0] == fetch(port, "/api/run/")[0] == 404
        store._conn.execute("DROP TABLE events")
        for path in ("/api/logs", "/api/overview", "/api/progress", "/api/run/r1", "/progress.json"):
            assert fetch(port, path) == (503, {"status": "database not readable"})
    finally:
        server.shutdown()
        server.server_close()
