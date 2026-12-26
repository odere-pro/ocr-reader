from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

from adapters.banks.toml_registry import TomlBankRegistry
from adapters.dashboard import Dashboard
from adapters.readers import FileReader
from adapters.recipes import MemoryRecipeStore
from adapters.store.memory import MemoryArtifactStore
from adapters.telemetry.insights import BY_NAME, GROUPS, INSIGHTS, MAX_DAYS, run_insight
from adapters.telemetry.private import ContentFreeRunStore
from adapters.telemetry.sqlite import SqliteRunStore, open_read_only
from application.pipeline import ParseStatementService
from application.ports import ParseRequest
from wiring import SystemClock

from .corpus_files import corpus_file
from .test_use_case import GOOD_MD, RAGGED_MD, FakeOCR

SECRET = "Anna Secret"


def seed(path: Path, *, content_free: bool) -> Path:
    inner = SqliteRunStore(path)
    store = ContentFreeRunStore(inner) if content_free else inner
    svc = ParseStatementService(
        clock=SystemClock(),
        reader=FileReader(dpi=72), store=MemoryArtifactStore(), banks=TomlBankRegistry(),
        recipes=MemoryRecipeStore(), ocr=FakeOCR([RAGGED_MD, GOOD_MD]), events=store, recorder=store,
    )  # fmt: skip
    for name in ("hb_export.csv", "usbank_mdy.csv", "photo_800px.jpg"):
        svc.parse(ParseRequest(data=corpus_file(name)[1], filename=f"{SECRET} {name}", interface="cli"))
    for _ in range(3):
        svc.parse(ParseRequest(data=b"", filename=f"{SECRET}.csv", interface="api"))
    store.emit("store.error", run_id="r9", error=SECRET)
    store.emit("job.started", run_id="r8")
    inner.emit("log.uvicorn", level="warning", message=SECRET)
    inner.close()
    return path


@pytest.fixture(scope="module", params=[False, True], ids=["host", "container"])
def db(request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory) -> Path:
    return seed(tmp_path_factory.mktemp("db") / "x.db", content_free=request.param)


@pytest.mark.req("REQ-24")
@pytest.mark.parametrize("name", sorted(BY_NAME))
def test_each_query_answers_and_holds_no_content(db: Path, tmp_path: Path, name: str):
    SqliteRunStore(tmp_path / "empty.db").close()
    with open_read_only(tmp_path / "empty.db") as c:
        assert run_insight(c, BY_NAME[name])[1] == []
    with open_read_only(db) as c:
        cols, rows = run_insight(c, BY_NAME[name])
        assert cols == run_insight(c, BY_NAME[name], MAX_DAYS)[0]
        assert not {"filename", "bank", "fields_json", "metadata_json", "message", "error"} & set(cols)
        assert SECRET not in str(rows)
        assert c.execute(BY_NAME[name].text()).fetchall() is not None


@pytest.mark.req("REQ-24")
@pytest.mark.parametrize("name", sorted(set(BY_NAME) - {"cache-hits"}))
def test_the_seeded_runs_are_found(db: Path, name: str):
    with open_read_only(db) as c:
        assert run_insight(c, BY_NAME[name])[1] or name in ("failing-gates",)


@pytest.mark.req("REQ-24")
def test_answers_are_right(db: Path):
    def rows(name: str) -> list[tuple]:
        with open_read_only(db) as c:
            return run_insight(c, BY_NAME[name])[1]

    assert rows("top-errors")[0][0:3] == ("empty_file", "unknown", 3)
    assert rows("repeat-failures")[0][1:4] == ("empty_file", "unknown", 3)
    assert rows("failed-stage") == [("read", "empty_file", 3)]
    assert rows("error-bursts")[0][1:3] == ("job.failed", 3)
    assert rows("telemetry-failures")[0][0:2] == ("store.error", 1)
    assert [r[0] for r in rows("stalled-jobs")] == ["r8"]
    assert {r[0] for r in rows("slow-stages")} == {"read", "extract", "transform"}


@pytest.mark.req("REQ-24")
def test_old_rows_stay_out(tmp_path: Path):
    store = SqliteRunStore(tmp_path / "x.db")
    store.emit("store.error")
    store._conn.execute("UPDATE events SET ts = '2020-01-01T00:00:00.000+00:00'")
    assert run_insight(store._conn, BY_NAME["telemetry-failures"])[1] == []
    assert run_insight(store._conn, BY_NAME["telemetry-failures"], MAX_DAYS)[1]
    store.close()


@pytest.mark.req("REQ-24")
def test_stored_text_that_is_no_json_breaks_nothing(tmp_path: Path):
    store = SqliteRunStore(tmp_path / "x.db")
    store.emit("stage.finished")
    store._conn.execute("UPDATE events SET fields_json = '{NaN'")
    store._conn.execute(
        "INSERT INTO runs (run_id, job_id, created, status, metadata_json) VALUES ('r', 'j', '2999', 'failed', '{NaN')"
    )
    answers = [run_insight(store._conn, insight) for insight in INSIGHTS]
    store.close()
    assert all(columns for columns, _ in answers)


@pytest.mark.req("REQ-24")
@pytest.mark.parametrize("days", [0, -1, MAX_DAYS + 1])
def test_days_have_a_limit(days: int):
    with pytest.raises(ValueError, match="days"):
        run_insight(sqlite3.connect(":memory:"), INSIGHTS[0], days)


@pytest.mark.req("REQ-24")
def test_the_registry_is_complete():
    assert len(BY_NAME) == len(INSIGHTS)
    assert {i.group for i in INSIGHTS} == set(GROUPS)
    assert all(i.question and i.reading for i in INSIGHTS)


@pytest.mark.req("REQ-26")
def test_the_dashboard_lists_them_by_group(db: Path):
    data = json.loads(Dashboard(db).sql(None))
    assert (data["query"], data["table"], data["error"]) == ("SELECT * FROM v_kpi", None, None)
    shown = {g["group"]: [q["label"] for q in g["questions"]] for g in data["insights"]}
    assert shown == {group: [i.question for i in INSIGHTS if i.group == group] for group in GROUPS}
    ready = {q["label"]: q["href"] for g in data["insights"] for q in g["questions"]}
    asked = parse_qs(urlsplit(ready[BY_NAME["top-errors"].question]).query)["q"][0]
    assert asked == BY_NAME["top-errors"].text()
    assert json.loads(Dashboard(db).sql(asked))["table"]["rows"][0][0] == "empty_file"


@pytest.mark.req("REQ-26")
def test_the_named_tables_views_and_examples_answer(db: Path):
    data = json.loads(Dashboard(db).sql(None))
    queries = [f"SELECT * FROM {name}" for name in (*data["tables"], *data["views"])]  # noqa: S608
    queries += [parse_qs(urlsplit(example["href"]).query)["q"][0] for example in data["examples"]]
    assert [json.loads(Dashboard(db).sql(query))["error"] for query in queries] == [None] * len(queries)
