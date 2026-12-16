from __future__ import annotations

import io
from collections.abc import Callable

import pytest

from ops.observe import Event, EventSink, JsonlSink, ObserveConfig, ObserveError, codes, make_event, parse_line
from ops.observe.fakes import MemorySink

pytestmark = pytest.mark.req("REQ-24")

CONFIG = ObserveConfig()
EVENTS = [
    make_event("parse.start", {"run_id": "r-1", "bytes": 1024}, CONFIG, at=1.5),
    make_event("parse.done", {"run_id": "r-1", "status": "ok", "rows": 9, "ms": 12.25, "ok": True}, CONFIG, at=2.0),
]


def _memory() -> tuple[EventSink, Callable[[], list[Event]]]:
    sink = MemorySink()
    return sink, lambda: list(sink.events)


def _jsonl() -> tuple[EventSink, Callable[[], list[Event]]]:
    stream = io.StringIO()
    sink = JsonlSink(stream)
    return sink, lambda: [parse_line(line, CONFIG) for line in stream.getvalue().splitlines()]


SINKS: dict[str, Callable[[], tuple[EventSink, Callable[[], list[Event]]]]] = {"fake": _memory, "real": _jsonl}


@pytest.mark.parametrize("kind", sorted(SINKS))
def test_a_sink_keeps_each_event_in_order(kind: str) -> None:
    sink, read_back = SINKS[kind]()
    for event in EVENTS:
        sink.emit(event)
    assert read_back() == EVENTS


@pytest.mark.parametrize(
    "line",
    ['{"event":"parse.done","at":1,"payee":"abc"}', '{"event":"parse.done"}', "[1]", "not json", '{"at":1}'],
)
def test_a_line_with_text_or_a_bad_shape_is_refused(line: str) -> None:
    with pytest.raises(ObserveError) as caught:
        parse_line(line, CONFIG)
    assert caught.value.code == codes.BAD_FIELD
