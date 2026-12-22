# pii-scan: synthetic

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from adapters.dashboard import Dashboard
from adapters.dashboard.log_pages import model_calls
from adapters.models.local import LocalLanguageModel
from adapters.models.tests.test_text_tokens import UsageProvider
from adapters.telemetry.insights import BY_NAME, run_insight
from adapters.telemetry.private import ContentFreeRunStore
from adapters.telemetry.reset import SqliteLogResetter
from adapters.telemetry.sqlite import SqliteRunStore, open_read_only, summary
from application.model_calls import ModelCall, timed
from application.ports import OCRResult
from application.ports.fakes import FixedClock
from domain.kernel.errors import ModelCallFailed, ModelNotEvaluated, ModelUnavailable, UntrustedServer
from tests.corpus_files import corpus_file
from tests.test_use_case import GOOD_MD, GOOD_RECIPE, FakeLLM, FakeOCR, odd_csv, req, service

KEYS = {"role", "model", "page", "tokens_in", "tokens_out", "seconds", "outcome"}
SECRET = "Anna Secret 19121212-1212"


class CountingOCR(FakeOCR):
    def transcribe(self, page, *, model, repair_context=None):
        r = super().transcribe(page, model=model, repair_context=repair_context)
        return OCRResult(markdown=r.markdown, model=r.model, seconds=r.seconds, prompt_tokens=100, completion_tokens=40)


def photo() -> Any:
    return req(*corpus_file("photo_800px.jpg"))


def calls_of(events: Any) -> list[dict[str, Any]]:
    return [{k: v for k, v in fields.items() if k in KEYS} for name, fields in events.events if name == "model.call"]


@pytest.mark.req("REQ-24")
def test_a_vision_call_is_logged_with_model_tokens_and_time():
    svc, _, events = service(ocr=CountingOCR([GOOD_MD]))
    models = svc.parse(photo()).metadata.models
    calls = calls_of(events)
    assert len(calls) == models.calls >= 1
    assert all(set(c) == KEYS for c in calls)
    assert {(c["role"], c["model"], c["page"], c["outcome"]) for c in calls} == {("vision", "vis", 1, "ok")}
    assert models.tokens_in == sum(c["tokens_in"] for c in calls) == 100 * len(calls)
    assert models.tokens_out == sum(c["tokens_out"] for c in calls) == 40 * len(calls)
    assert models.seconds == pytest.approx(sum(c["seconds"] for c in calls), abs=0.01)
    assert models.used == ["vis"]


@pytest.mark.req("REQ-24")
@pytest.mark.parametrize(
    ("error", "outcome", "counted"),
    [(ModelCallFailed(SECRET), "model_error", True), (ModelUnavailable(SECRET), "model_unavailable", False)],
)
def test_a_failed_vision_call_is_counted_and_its_text_is_not_logged(error: Exception, outcome: str, counted: bool):
    svc, _, events = service(ocr=FakeOCR([error]))
    models = svc.parse(photo()).metadata.models
    calls = calls_of(events)
    assert len(calls) >= 1
    assert models.calls == (len(calls) if counted else 0)
    assert models.used == (["vis"] if counted else [])
    assert calls[0]["outcome"] == outcome
    assert calls[0]["tokens_in"] is None
    assert SECRET not in json.dumps(calls)


@pytest.mark.req("REQ-23")
@pytest.mark.req("REQ-24")
def test_a_build_without_an_eval_record_adds_no_call_and_no_model_time():
    svc, _, events = service(ocr=FakeOCR([ModelNotEvaluated("no record")]), clock=FixedClock(step=0.5))
    models = svc.parse(photo()).metadata.models
    assert calls_of(events)[0]["outcome"] == "model_not_evaluated"
    assert (models.calls, models.seconds, models.used) == (0, 0, [])


@pytest.mark.req("REQ-24")
def test_tokens_a_server_does_not_report_are_unknown_not_zero():
    svc, _, events = service(ocr=FakeOCR([GOOD_MD]))
    svc.parse(photo())
    assert calls_of(events)[0]["tokens_in"] is None


@pytest.mark.req("REQ-24")
def test_both_calls_of_a_bank_question_and_the_draft_are_counted():
    nobody = {"bank": "Nowhere Bank", "confidence": 0.9, "evidence": []}
    svc, _, events = service(llm=FakeLLM([nobody, nobody, GOOD_RECIPE]))
    models = svc.parse(req("odd.csv", odd_csv(preamble=("Kontoutdrag",)))).metadata.models
    roles = [c["role"] for c in calls_of(events)]
    assert roles[:2] == ["identify_bank", "identify_bank"]
    assert "draft_recipe" in roles
    assert models.calls == len(roles)


@pytest.mark.req("REQ-24")
def test_calls_past_the_debug_log_are_still_counted(monkeypatch):
    monkeypatch.setattr("application.model_calls.provenance.MAX_AGENT_CALLS", 0)
    svc, _, _ = service(llm=LocalLanguageModel(UsageProvider(GOOD_RECIPE)))
    models = svc.parse(req("odd.csv", odd_csv())).metadata.models
    assert models.calls >= 1
    assert (models.tokens_in, models.tokens_out) == (11 * models.calls, 7 * models.calls)


@pytest.mark.req("REQ-24")
def test_tokens_of_an_answer_that_is_no_json_are_counted():
    class BadJson(UsageProvider):
        def complete_json(self, *, model, system, prompt, schema):
            self.last_usage = self.usage
            raise ModelCallFailed("not JSON")

    svc, _, events = service(llm=LocalLanguageModel(BadJson({})))
    models = svc.parse(req("odd.csv", odd_csv())).metadata.models
    call = calls_of(events)[0]
    assert (call["outcome"], call["tokens_in"], call["tokens_out"]) == ("model_error", 11, 7)
    assert models.tokens_in == 11 * models.calls


@pytest.mark.req("REQ-24")
def test_a_call_that_never_reached_the_server_has_no_old_tokens():
    class FailsLater(UsageProvider):
        def complete_json(self, *, model, system, prompt, schema):
            if self.answer:
                self.answer, answer = None, self.answer
                self.last_usage = self.usage
                return answer
            raise ModelCallFailed("gone")

    lm = LocalLanguageModel(FailsLater({"a": 1}))
    lm.complete_json(model="m", system="s", prompt="p", schema={})
    with pytest.raises(ModelCallFailed):
        lm.complete_json(model="m", system="s", prompt="p", schema={})
    assert lm.last_usage == (0, 0)


@pytest.mark.req("REQ-24")
@pytest.mark.parametrize("failing", [False, True])
def test_a_log_that_cannot_be_written_changes_no_answer(failing: bool):
    def full(_: ModelCall) -> None:
        raise OSError("disk full")

    if failing:
        with pytest.raises(ModelCallFailed), timed("vision", "m", full, clock=FixedClock()):
            raise ModelCallFailed("x")
        return
    with timed("vision", "m", full, clock=FixedClock()):
        pass


@pytest.mark.req("REQ-24")
def test_a_refused_server_does_not_report_the_tokens_of_the_call_before():
    class Refuses:
        calls = 0

        def check(self) -> None:
            self.calls += 1
            if self.calls > 1:
                raise UntrustedServer("ssh")

    lm = LocalLanguageModel(UsageProvider({"a": 1}), guard=Refuses())  # type: ignore
    lm.complete_json(model="m", system="s", prompt="p", schema={})
    with pytest.raises(UntrustedServer):
        lm.complete_json(model="m", system="s", prompt="p", schema={})
    assert lm.last_usage == (0, 0)


@pytest.mark.req("REQ-24")
@pytest.mark.parametrize("text", [None, "{", "[]", "1", "[" * 100_000])
def test_an_odd_call_event_does_not_break_the_page(text: str | None):
    assert model_calls([{"event": "model.call", "ts": "t", "fields_json": text}]) == []


@pytest.mark.req("REQ-24")
def test_a_stopped_process_is_not_a_call_outcome():
    seen: list[ModelCall] = []
    with pytest.raises(KeyboardInterrupt), timed("vision", "m", seen.append, clock=FixedClock()):
        raise KeyboardInterrupt
    assert seen == []


def run_db(path: Path, *, content_free: bool = False) -> SqliteRunStore:
    inner = SqliteRunStore(path)
    store = ContentFreeRunStore(inner) if content_free else inner
    svc, _, _ = service(ocr=CountingOCR([GOOD_MD]))
    svc.events, svc.recorder = store, store
    svc.parse(photo())
    return inner


@pytest.mark.req("REQ-24")
@pytest.mark.parametrize("content_free", [False, True], ids=["host", "container"])
def test_the_run_database_keeps_calls_and_totals(tmp_path: Path, content_free: bool):
    run_db(tmp_path / "x.db", content_free=content_free).close()
    with open_read_only(tmp_path / "x.db") as c:
        row = c.execute("SELECT model_calls, tokens_in, tokens_out, model_seconds, metadata_json FROM runs").fetchone()
        view = c.execute("SELECT * FROM v_model_calls").fetchone()
        kpi = summary(c)
        cols, rows = run_insight(c, BY_NAME["model-cost"])
    assert row["tokens_in"] == 100 * row["model_calls"]
    assert row["model_seconds"] is not None
    assert json.loads(row["metadata_json"])["models"]["seconds"] == row["model_seconds"]
    assert (view["model"], view["role"], view["calls"], view["failed"]) == ("vis", "vision", row["model_calls"], 0)
    assert (view["tokens_in"], view["tokens_out"]) == (row["tokens_in"], row["tokens_out"])
    assert (kpi["tokens_in"], kpi["tokens_out"]) == (row["tokens_in"], row["tokens_out"])
    assert "tokens_in" in cols
    assert len(rows) == 1


@pytest.mark.req("REQ-24")
def test_a_log_reset_keeps_the_totals_of_the_runs(tmp_path: Path):
    store = run_db(tmp_path / "x.db")
    store.close()
    SqliteLogResetter(tmp_path / "x.db", lambda: None).reset("events")
    with open_read_only(tmp_path / "x.db") as c:
        assert c.execute("SELECT COUNT(*) FROM v_model_calls").fetchone()[0] == 0
        assert summary(c)["tokens_in"] >= 100


@pytest.mark.req("REQ-24")
def test_an_event_that_is_no_json_does_not_break_the_view(tmp_path: Path):
    store = SqliteRunStore(tmp_path / "x.db")
    store._conn.execute("INSERT INTO events (ts, event, level, fields_json) VALUES ('2026', 'model.call', 'info', '{')")
    store._conn.commit()
    store.close()
    with open_read_only(tmp_path / "x.db") as c:
        rows = c.execute("SELECT * FROM v_model_calls").fetchall()
    assert len(rows) == 1


@pytest.mark.req("REQ-24")
def test_the_dashboard_shows_tokens_time_and_the_calls_of_a_run(tmp_path: Path):
    run_db(tmp_path / "x.db").close()
    dash = Dashboard(tmp_path / "x.db")
    with open_read_only(tmp_path / "x.db") as c:
        run_id = c.execute("SELECT run_id FROM runs").fetchone()[0]
    overview, run = dash.overview().decode(), dash.run(run_id).decode()
    for text in ("Tokens in / out", "Model time (s)", "Model calls by role"):
        assert text in overview
    assert "<h2>Model calls</h2>" in run
    assert "vision" in run
