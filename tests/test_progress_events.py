"""Progress events: what a job tells while it runs, so a slow page is never silent."""

from __future__ import annotations

import pytest

from adapters.readers import FileReader
from adapters.telemetry.private import ContentFreeRunStore
from adapters.telemetry.sinks import RecordingEventSink
from domain.errors import ConfigurationError

from .corpus_files import corpus_file
from .test_use_case import GOOD_MD, RAGGED_MD, FakeOCR, hb_csv, req, service


def of(events: RecordingEventSink, name: str) -> list[dict]:
    return [fields for event, fields in events.events if event == name]


@pytest.mark.req("REQ-24")
def test_each_stage_starts_before_it_finishes():
    svc, _, events = service()
    svc.parse(req(*hb_csv()))
    stages = [(e, f["stage"]) for e, f in events.events if e.startswith("stage.")]
    assert stages == [(f"stage.{w}", s) for s in ("read", "extract", "transform") for w in ("started", "finished")]


@pytest.mark.req("REQ-24")
def test_progress_callback_sees_each_stage_start():
    seen: list[tuple[str, float]] = []
    svc, _, _ = service()
    svc.parse(req(*hb_csv()), progress=lambda s, f: seen.append((s, f)))
    assert [s for s, f in seen if f == 0.0] == ["read", "extract", "transform"]


@pytest.mark.req("REQ-24")
def test_a_page_is_announced_before_it_is_read():
    svc, _, events = service(FakeOCR([GOOD_MD]))
    svc.parse(req(*corpus_file("photo_800px.jpg")))
    names = events.names()
    assert names.index("page.started") < names.index("page.ocr")
    page = of(events, "page.started")[0]
    assert (page["page"], page["pages_done"], page["pages_total"]) == (1, 0, 1)


@pytest.mark.req("REQ-24")
def test_a_second_reading_of_a_page_is_announced():
    svc, _, events = service(FakeOCR([RAGGED_MD, GOOD_MD]))
    svc.parse(req(*corpus_file("photo_800px.jpg")))
    again = of(events, "page.reread")
    assert again
    assert {e["page"] for e in again} == {1}
    assert all(e["reading"] for e in again)


@pytest.mark.req("REQ-24")
@pytest.mark.parametrize("error", [ConfigurationError("wired wrong"), KeyboardInterrupt()])
def test_a_job_that_raises_leaves_a_terminal_event(error):
    class Broken(FileReader):
        def read(self, *args, **kwargs):
            raise error

    svc, _, events = service()
    svc.reader = Broken()
    with pytest.raises(type(error)):
        svc.parse(req(*hb_csv()))
    assert of(events, "job.aborted")[0]["error"] == type(error).__name__
    assert "wired wrong" not in str(of(events, "job.aborted"))


@pytest.mark.req("REQ-24")
def test_the_container_log_keeps_page_numbers_and_nothing_else():
    inner = RecordingEventSink()
    ContentFreeRunStore(inner).emit(  # type: ignore[arg-type]
        "page.started", run_id="r", job_id="j", page=2, pages_done=1, pages_total=3, reading="retry", filename="a.pdf"
    )
    assert inner.events == [
        ("page.started", {"run_id": "r", "job_id": "j", "page": 2, "pages_done": 1, "pages_total": 3})
    ]
