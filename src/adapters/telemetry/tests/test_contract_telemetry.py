from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from adapters.sidecar.tests.running import fake_handlers, running_sidecar
from adapters.sidecar_client import (
    SidecarEventSink,
    SidecarLink,
    SidecarLogResetter,
    SidecarReadinessCheck,
    SidecarRunCancels,
    SidecarRunLookup,
    SidecarRunRecorder,
)
from adapters.telemetry.cancels import SqliteRunCancels
from adapters.telemetry.reset import SqliteLogResetter
from adapters.telemetry.run_lookup import SqliteReadinessCheck, SqliteRunLookup
from adapters.telemetry.sinks import JsonlEventSink
from adapters.telemetry.sqlite import SqliteRunStore
from application.ports import EventSink, LogResetter, ReadinessCheck, RunCancelStore, RunLookup, RunRecorder
from application.ports.fakes import FakeEventSink, FakeReadinessCheck, FakeRunLog, failed_metadata

pytestmark = pytest.mark.req("REQ-28")

CONTRACTS = (
    "RunRecorder",
    "RunLookup",
    "RunCancels",
    "CancelRequested",
    "RunCancelStore",
    "LogResetter",
    "ReadinessCheck",
    "EventSink",
)


@dataclass
class RunLog:
    recorder: RunRecorder
    lookup: RunLookup
    cancels: RunCancelStore
    resetter: LogResetter
    check: ReadinessCheck
    sink: EventSink


def _real(tmp_path: Path) -> RunLog:
    db = tmp_path / "runs.db"
    store = SqliteRunStore(db)
    return RunLog(
        store,
        SqliteRunLookup(db),
        SqliteRunCancels(db),
        SqliteLogResetter(db, lambda: None),
        SqliteReadinessCheck(db),
        JsonlEventSink(tmp_path / "events.jsonl"),
    )


def _sidecar(tmp_path: Path) -> Iterator[RunLog]:
    real = _real(tmp_path)
    log = RunLookupStore(real.recorder, real.lookup)
    handlers = fake_handlers(
        events=real.sink, log=log, checks=[real.check], cancels=real.cancels, resetter=real.resetter
    )
    with running_sidecar(handlers) as path:
        link = SidecarLink(path)
        yield RunLog(
            SidecarRunRecorder(link),
            SidecarRunLookup(link),
            SidecarRunCancels(link),
            SidecarLogResetter(link),
            SidecarReadinessCheck(link),
            SidecarEventSink(link),
        )


@dataclass
class RunLookupStore:
    recorder: RunRecorder
    lookup: RunLookup

    def record_run(self, meta: dict[str, Any]) -> None:
        self.recorder.record_run(meta)

    def add_run(self, meta: dict[str, Any]) -> bool:
        return self.recorder.add_run(meta)

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        return self.lookup.get_run(run_id)


@pytest.fixture(params=["fake", "real", "sidecar"])
def log(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[RunLog]:
    if request.param == "sidecar":
        yield from _sidecar(tmp_path)
        return
    if request.param == "real":
        yield _real(tmp_path)
        return
    fake = FakeRunLog()
    yield RunLog(fake, fake, fake, fake, FakeReadinessCheck(), FakeEventSink())


def test_a_recorded_run_is_found_until_a_full_reset(log: RunLog) -> None:
    assert log.lookup.get_run("fake") is None
    log.recorder.record_run(failed_metadata("x.csv", "empty_file").model_dump(mode="json"))
    found = log.lookup.get_run("fake")
    assert found is not None
    assert found["run_id"] == "fake"
    assert log.resetter.reset("all").scope == "all"
    assert log.lookup.get_run("fake") is None


def test_an_added_run_is_new_once_and_then_found(log: RunLog) -> None:
    meta = failed_metadata("x.csv", "empty_file").model_dump(mode="json")
    assert log.recorder.add_run(meta) is True
    assert log.recorder.add_run(meta) is False
    found = log.lookup.get_run("fake")
    assert found is not None
    assert found["run_id"] == "fake"


def test_no_run_is_active_or_cancelled(log: RunLog) -> None:
    log.recorder.record_run(failed_metadata("x.csv", "empty_file").model_dump(mode="json"))
    assert log.cancels.active() == []
    assert log.cancels.request("missing") is False
    assert log.cancels.requested("missing") is False


def test_a_check_gives_text_and_a_sink_takes_an_event(log: RunLog) -> None:
    assert isinstance(log.check.name, str)
    assert isinstance(log.check.check(), str)
    log.sink.emit("contract.checked", rows=1)
