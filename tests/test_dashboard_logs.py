"""The dashboard's log, run and progress pages: filters, paging, popup, colors and help texts."""

from __future__ import annotations

import html
import json
import re
import sqlite3
import threading
import urllib.error
import urllib.request
from collections.abc import Iterator
from pathlib import Path

import pytest

from adapters.dashboard import Dashboard, metrics, serve, tips
from adapters.dashboard.json_view import json_html, stored_json
from adapters.dashboard.log_pages import MAX_SUMMARY, REFRESH_S, duration, logs_page, summary_of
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


def links(page: str, text: str) -> list[str]:
    return [html.unescape(h) for h in re.findall(rf'<a href="([^"]*)">{text}</a>', page)]


def add_runs(store: SqliteRunStore, n: int) -> None:
    for i in range(n):
        store._conn.execute(
            "INSERT INTO runs (run_id, job_id, created, status, bank) VALUES (?, 'j', ?, 'ok', 'SEB')",
            (f"run{i:03}", f"2026-01-01T00:{i // 60:02}:{i % 60:02}Z"),
        )
    store._conn.commit()


# ------------------------------------------------------------------ logs


@pytest.mark.req("REQ-26")
def test_pager_links_keep_the_filters(store, dash):
    for _ in range(60):
        store.emit("job.started", run_id="r1")
    page = dash.logs(query={"run": "r1", "level": "info", "size": "25"}).decode()
    (older, *_) = links(page, "Older")
    assert older == "/logs?level=info&run=r1&size=25&before=36"
    assert links(page, "Newer") == []
    second = dash.logs(query={"run": "r1", "size": "25", "before": "36"}).decode()
    assert links(second, "Newer")[0] == "/logs?run=r1&size=25&after=35"
    assert links(second, "Newest")[0] == "/logs?run=r1&size=25"


@pytest.mark.req("REQ-26")
def test_the_form_keeps_what_was_asked(dash):
    page = dash.logs(query={"level": "error", "event": "job.*", "text": 'a"b', "since": "2026-01-02"}).decode()
    assert '<option value="error" selected>' in page
    assert 'value="job.*"' in page
    assert 'value="a&quot;b"' in page
    assert 'value="2026-01-02T00:00"' in page


@pytest.mark.req("REQ-26")
@pytest.mark.parametrize(
    "bad",
    [{"before": "x"}, {"after": "-1"}, {"before": "9" * 40}, {"before": "²"}, {"since": "soon"}, {"level": "loud"}],
)
def test_a_bad_filter_is_ignored_and_told(store, dash, bad):
    store.emit("job.started")
    page = dash.logs(query=bad).decode()
    assert f"Ignored: {next(iter(bad))}" in page
    assert "job.started</button>" in page


@pytest.mark.req("REQ-26")
@pytest.mark.parametrize("value", ["{attrs}", "{value}", "{0}"])
def test_a_filter_value_is_never_a_place_to_fill_in(dash, value):
    page = html.unescape(dash.runs(query={"bank": value}).decode())
    assert f'<option value="{value}" selected>{value}</option>' in page
    assert "<option value=>" not in page


@pytest.mark.req("REQ-26")
def test_everything_from_the_log_is_escaped(store, dash):
    store.emit(f"log.{EVIL}", level=EVIL, run_id=EVIL, job_id=EVIL, message=EVIL, **{EVIL: [EVIL]})
    store.emit("job.started", run_id=EVIL)
    pages = [dash.logs(query=dict.fromkeys(EventFilter.names(), EVIL)), dash.logs(), dash.run(EVIL), dash.overview(),
             dash.runs(query=dict.fromkeys(RunFilter.names(), EVIL)), dash.progress()]  # fmt: skip
    assert all(b"<script" not in p for p in pages)


@pytest.mark.req("REQ-26")
def test_each_line_opens_a_popup_with_the_whole_event(store, dash):
    store.emit("page.failed", run_id="r1", job_id="j1", error="line one\nline two", page=3, ok=None)
    page = dash.logs().decode()
    assert '<button type="button" class="open" popovertarget="ev1">page.failed</button>' in page
    popup = page[page.index('id="ev1"') :]
    assert '<a href="/run/r1">r1</a>' in popup
    assert 'popovertargetaction="hide"' in popup
    assert '<span class="jk">&quot;page&quot;</span>: <span class="jd">3</span>' in popup
    assert "\n    line one\n    line two" in popup
    assert "contenteditable" not in page
    assert "<script" not in page


@pytest.mark.req("REQ-26")
@pytest.mark.parametrize("level", ["info", "warning", "error", "critical"])
def test_each_level_has_its_color_and_its_word(store, dash, level):
    store.emit("log.x", level=level)
    page = dash.logs().decode()
    assert f'<span class="lv lv-{level}">{level}</span>' in page
    assert f".lv-{level}{{" in page


@pytest.mark.req("REQ-26")
def test_a_search_that_takes_too_long_is_told(store, monkeypatch):
    def slow(*args, **kwargs):
        raise sqlite3.OperationalError("interrupted")

    monkeypatch.setattr("adapters.dashboard.log_pages.event_page", slow)
    monkeypatch.setattr("adapters.dashboard.log_pages.run_page", slow)
    dash = Dashboard(store.path)
    assert b"took too long" in dash.logs()
    assert b"took too long" in dash.runs()


@pytest.mark.req("REQ-26")
def test_another_database_error_is_not_hidden(store):
    store._conn.execute("DROP TABLE events")
    with pytest.raises(sqlite3.OperationalError, match="no such table"):
        logs_page(store._conn, {})


@pytest.mark.req("REQ-26")
def test_summary_is_one_short_line():
    assert summary_of('{"a": 1, "trace_id": "t", "b": null, "c": "x\\ny"}') == "a=1 c=x y"
    assert len(summary_of(json.dumps({"a": "x" * 500}))) == MAX_SUMMARY + 1
    assert summary_of("not json") == "not json"
    assert summary_of(None) == ""


@pytest.mark.req("REQ-26")
def test_a_long_filter_value_is_cut():
    assert len(EventFilter.of({"text": "x" * 5000})[0].text) == MAX_FILTER_CHARS


# ------------------------------------------------------------------ json


@pytest.mark.req("REQ-26")
def test_json_view_colors_each_kind_of_value():
    text = json_html({"s": "ä<", "n": 1.5, "t": True, "z": None, "e": {}, "l": [1, []]})
    plain = html.unescape(re.sub(r"<[^>]+>", "", text))
    assert json.loads(plain) == {"s": "ä<", "n": 1.5, "t": True, "z": None, "e": {}, "l": [1, []]}
    for css in ("jk", "js", "jd", "jn"):
        assert f'class="{css}"' in text


@pytest.mark.req("REQ-26")
@pytest.mark.parametrize("text", ["{", "[" * 100_000, EVIL])
def test_text_that_is_no_json_is_shown_as_it_is(text):
    shown = stored_json(text)
    assert html.escape(text) in shown


# ------------------------------------------------------------------ runs and progress


@pytest.mark.req("REQ-26")
def test_runs_are_paged_with_their_filters(store, dash):
    add_runs(store, 60)
    page = dash.runs(query={"bank": "SEB", "size": "25", "page": "2"}).decode()
    assert "Page 2 of 3, 60 run(s)" in page
    assert links(page, "Next") == ["/runs?bank=SEB&size=25&page=3"]
    assert links(page, "Previous") == ["/runs?bank=SEB&size=25&page=1"]
    assert "Ignored: page" in dash.runs(query={"page": "two"}).decode()


@pytest.mark.req("REQ-26")
def test_progress_shows_the_page_being_read(store, dash):
    store.emit("job.started", run_id="r1", filename="a.pdf")
    store.emit("stage.started", run_id="r1", stage="extract")
    store.emit("page.started", run_id="r1", page=2, pages_done=1, pages_total=4)
    store.emit("page.reread", run_id="r1", page=2, reading="retry")
    page = dash.progress().decode()
    assert f"<meta http-equiv=refresh content={REFRESH_S}>" in page
    assert '<progress value="1" max="4"' in page
    assert "page 2, retry" in page
    assert 'st-running">running' in page
    assert json.loads(dash.progress_json())["jobs"][0]["fraction"] == 0.25
    assert "a.pdf" in dash.overview().decode()
    assert "Not finished" in dash.run("r1").decode()


@pytest.mark.req("REQ-26")
def test_no_progress(dash):
    assert "No file is being read" in dash.progress().decode()
    assert json.loads(dash.progress_json()) == {"jobs": []}


@pytest.mark.req("REQ-26")
def test_only_the_progress_page_refreshes(dash):
    assert all(b"http-equiv=refresh" not in p for p in (dash.overview(), dash.logs(), dash.runs(), dash.sql(None)))


@pytest.mark.req("REQ-26")
def test_duration():
    assert (duration(5.9), duration(125)) == ("5 s", "2 min 5 s")


# ------------------------------------------------------------------ metric kinds and help texts


@pytest.mark.req("REQ-26")
def test_each_metric_shows_its_kind(dash):
    page = dash.overview().decode()
    assert page.count('class="tile north"') == 1
    for kind, name in metrics.KIND_NAMES.items():
        assert f'class="dot {kind}"' in page
        assert name in page
    for tile in metrics.TILES:
        assert html.escape(tile.label) in page
    assert [t.label for t in metrics.TILES if t.kind == "north"] == ["Straight-through rate (north star)"]


@pytest.mark.req("REQ-26")
def test_help_texts_are_there_and_short():
    texts = [t.tip for t in (*metrics.TILES, *metrics.CARDS)]
    texts += [metrics.SERVICES_TIP, metrics.PROGRESS_TIP, metrics.DAILY_TIP, metrics.RECENT_TIP]
    for group in (tips.NAV, tips.KINDS, tips.COLUMNS, tips.LOG_FILTERS, tips.RUN_FILTERS):
        texts += group.values()
    assert all(1 <= len(t) <= tips.MAX_TIP for t in texts)
    assert set(tips.LOG_FILTERS) == {*EventFilter.names(), "size"}
    assert set(tips.RUN_FILTERS) == {*RunFilter.names(), "size"}


@pytest.mark.req("REQ-26")
def test_each_column_of_the_log_and_run_lists_has_a_help_text(store, dash):
    add_runs(store, 1)
    store.emit("job.started", run_id="r1")
    for page in (dash.logs(), dash.runs(), dash.progress()):
        headings = re.findall(r"<th>(.*?)</th>", page.decode())
        assert headings
        assert all('role="tooltip"' in h for h in headings)


@pytest.mark.req("REQ-26")
def test_help_text_ids_are_unique_on_a_page(store, dash):
    add_runs(store, 1)
    for page in (dash.overview(), dash.logs(), dash.runs(), dash.progress()):
        ids = re.findall(r' id="([^"]+)"', page.decode())
        assert len(ids) == len(set(ids))


# ------------------------------------------------------------------ over HTTP


@pytest.mark.req("REQ-26")
def test_pages_over_http(store):
    store.emit("job.started", run_id="r1")
    server = serve(store.path, port=0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    port = server.server_address[1]
    try:
        for path in ("/logs?level=info&text=%25%27&before=abc", "/runs?page=-1&since=x", "/progress", "/progress.json"):
            url = f"http://127.0.0.1:{port}{path}"
            with urllib.request.urlopen(url) as resp:  # lint-tests: ok loopback test server
                assert resp.status == 200
                assert "script-src" not in resp.headers["Content-Security-Policy"]
                assert "default-src 'none'" in resp.headers["Content-Security-Policy"]
        store._conn.execute("DROP TABLE events")
        with pytest.raises(urllib.error.HTTPError) as err:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/logs")  # lint-tests: ok loopback test server
        assert err.value.code == 503
    finally:
        server.shutdown()
        server.server_close()
