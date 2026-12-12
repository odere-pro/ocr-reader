"""The idempotency key covers tool version and effective model; every run gets a trace_id."""

from __future__ import annotations

import pytest

from adapters.banks.toml_registry import TomlBankRegistry
from adapters.readers import FileReader
from adapters.recipes import MemoryRecipeStore
from adapters.store.memory import MemoryArtifactStore
from adapters.telemetry.sinks import RecordingEventSink
from application.pipeline import ParseStatementService
from application.ports import ParseOptions, ParseRequest
from application.settings import EngineSettings

from .corpus_files import corpus_file


def _svc(store, events, **settings) -> ParseStatementService:
    return ParseStatementService(
        reader=FileReader(dpi=72),
        store=store,
        banks=TomlBankRegistry(),
        recipes=MemoryRecipeStore(),
        events=events,
        settings=EngineSettings(**settings),
    )


def _req(trace_id: str | None = None) -> ParseRequest:
    name, data = corpus_file("hb_export.csv")
    return ParseRequest(data=data, filename=name, options=ParseOptions(), trace_id=trace_id)


@pytest.mark.req("REQ-07")
def test_different_tool_version_is_a_cache_miss():
    store, events = MemoryArtifactStore(), RecordingEventSink()
    a = _svc(store, events, model="m", tool_version="1.0").parse(_req())
    b = _svc(store, events, model="m", tool_version="2.0").parse(_req())
    assert a.metadata.idempotency_key != b.metadata.idempotency_key
    assert "job.cached" not in events.names()


@pytest.mark.req("REQ-07")
def test_different_effective_model_is_a_cache_miss():
    store, events = MemoryArtifactStore(), RecordingEventSink()
    a = _svc(store, events, model="m1", tool_version="1.0").parse(_req())
    b = _svc(store, events, model="m2", tool_version="1.0").parse(_req())
    assert a.metadata.idempotency_key != b.metadata.idempotency_key
    assert "job.cached" not in events.names()


@pytest.mark.req("REQ-07")
def test_same_version_and_model_is_a_cache_hit():
    store, events = MemoryArtifactStore(), RecordingEventSink()
    svc = _svc(store, events, model="m", tool_version="1.0")
    svc.parse(_req())
    svc.parse(ParseRequest(**{**_req().model_dump(), "options": ParseOptions(use_cache=True)}))
    assert "job.cached" in events.names()


@pytest.mark.req("REQ-07")
def test_missing_trace_id_is_generated_on_every_event():
    store, events = MemoryArtifactStore(), RecordingEventSink()
    result = _svc(store, events, model="m").parse(_req())
    assert result.metadata.trace_id
    assert events.events
    assert {f["trace_id"] for _, f in events.events} == {result.metadata.trace_id}


@pytest.mark.req("REQ-07")
def test_caller_trace_id_is_kept():
    store, events = MemoryArtifactStore(), RecordingEventSink()
    result = _svc(store, events, model="m").parse(_req("abc123"))
    assert result.metadata.trace_id == "abc123"
