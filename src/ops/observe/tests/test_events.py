from __future__ import annotations

import pytest

from ops.observe import Event, ObserveConfig, ObserveError, Recorder, codes, make_event, metrics
from ops.observe.fakes import FakeClock, MemorySink

pytestmark = pytest.mark.req("REQ-24")

CONFIG = ObserveConfig()


def test_an_event_keeps_codes_ids_counts_and_times() -> None:
    fields = {"run_id": "r-1", "code": "model_error", "rows": 12, "ms": 40.5, "ok": False, "trace_id": None}
    event = make_event("model.call", fields, CONFIG, at=10.0)
    assert event == Event("model.call", 10.0, fields)


@pytest.mark.parametrize(
    "fields",
    [
        {"payee": "abc"},
        {"code": "two words"},
        {"code": "Coffee shop, Main St"},
        {"code": "x" * 200},
        {"rows": float("nan")},
        {"rows": [1, 2]},
        {"rows": {"a": 1}},
    ],
)
def test_a_text_field_or_a_field_off_the_list_is_refused(fields: dict) -> None:
    with pytest.raises(ObserveError) as caught:
        make_event("parse.done", fields, CONFIG, at=0.0)
    assert caught.value.code == codes.BAD_FIELD


@pytest.mark.parametrize("name", ["", "Parse Done", "parse done", "x" * 80])
def test_a_bad_event_name_is_refused(name: str) -> None:
    with pytest.raises(ObserveError) as caught:
        make_event(name, {}, CONFIG, at=0.0)
    assert caught.value.code == codes.BAD_FIELD


def test_the_recorder_stamps_the_clock_time_and_sends_to_the_sink() -> None:
    sink = MemorySink()
    recorder = Recorder(CONFIG, sink, FakeClock(now=5.0))
    recorder.emit("parse.done", run_id="r-1", rows=3)
    assert sink.events == [Event("parse.done", 5.0, {"run_id": "r-1", "rows": 3})]


def test_metrics_count_events_codes_and_time() -> None:
    events = [
        make_event("model.call", {"code": "ok", "ms": 10.0, "in_tokens": 5}, CONFIG, at=1.0),
        make_event("model.call", {"code": "timeout", "ms": 30.0, "in_tokens": 7}, CONFIG, at=2.0),
        make_event("parse.done", {"error_code": "timeout", "rows": 4}, CONFIG, at=3.0),
    ]
    found = metrics(events)
    assert dict(found.counts) == {"model.call": 2, "parse.done": 1}
    assert dict(found.codes) == {"ok": 1, "timeout": 2}
    assert dict(found.ms_total) == {"model.call": 40.0}
    assert dict(found.ms_max) == {"model.call": 30.0}
    assert dict(found.totals) == {"in_tokens": 12, "rows": 4}


def test_metrics_of_no_events_are_empty() -> None:
    found = metrics([])
    assert (dict(found.counts), dict(found.codes), dict(found.totals)) == ({}, {}, {})
