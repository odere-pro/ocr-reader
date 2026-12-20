# pii-scan: synthetic

from __future__ import annotations

import io
import tempfile
import time
from pathlib import Path
from typing import Any

import pytest

from adapters.models.local import LocalVisionOCR
from adapters.sidecar.tests.running import fake_handlers, running_sidecar
from adapters.sidecar.wire import SOCKET_ENV
from adapters.sidecar_client import (
    SidecarLanguageModel,
    SidecarLink,
    SidecarLogResetter,
    SidecarReadinessCheck,
    SidecarRunCancels,
    SidecarRunLookup,
    SidecarRunRecorder,
    SidecarVisionOCR,
)
from application.ports import ParseRequest, ParseResult, VisionOCR
from application.ports.fakes import FakeRunLog
from application.runs import job_scope
from domain.kernel.errors import OcrReaderError
from wiring import ReaderConfig, build_service, sidecar_socket_from

from .fakes import FakeProvider
from .test_use_case import GOOD_MD, req, service

pytestmark = pytest.mark.req("REQ-28")

CLIENT_LIMIT_S = 5.0


def _png() -> bytes:
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (60, 40), "white").save(buf, format="PNG")
    return buf.getvalue()


def _request() -> ParseRequest:
    return req("p.png", _png())


def _parse(ocr: VisionOCR) -> ParseResult:
    svc, _, _ = service(ocr)
    return svc.parse(_request())


def _report(result: ParseResult) -> dict[str, Any]:
    return result.report.model_dump(mode="json")


def test_a_parse_through_the_sidecar_gives_the_in_process_report() -> None:
    local = _parse(LocalVisionOCR(FakeProvider(GOOD_MD)))  # type: ignore[arg-type]
    handlers = fake_handlers(LocalVisionOCR(FakeProvider(GOOD_MD)))  # type: ignore[arg-type]
    with running_sidecar(handlers) as path:
        remote = _parse(SidecarVisionOCR(SidecarLink(path, time_limit_s=CLIENT_LIMIT_S)))
    assert remote.metadata.status == local.metadata.status
    assert len(remote.report.transactions) == 3
    assert _report(remote) == _report(local)
    assert remote.csv == local.csv


def _config(folder: Path, **fields: Any) -> ReaderConfig:
    return ReaderConfig(out_dir=folder / "out", recipes_dir=folder / "recipes", **fields)


def _sidecar_log() -> tuple[FakeRunLog, Any]:
    log = FakeRunLog()
    return log, fake_handlers(LocalVisionOCR(FakeProvider(GOOD_MD)), log=log)  # type: ignore[arg-type]


def test_a_service_wired_to_the_sidecar_gives_the_in_process_report(tmp_path: Path) -> None:
    ocr = LocalVisionOCR(FakeProvider(GOOD_MD))  # type: ignore[arg-type]
    with build_service(_config(tmp_path / "a", provider="none"), ocr=ocr) as svc:
        local = svc.parse(_request())
    log, handlers = _sidecar_log()
    with running_sidecar(handlers) as path, build_service(_config(tmp_path / "b", sidecar_socket=path)) as svc:
        remote = svc.parse(_request())
        found = svc.runs.get_run(remote.metadata.run_id) if svc.runs is not None else None
    assert remote.metadata.status == local.metadata.status
    assert len(remote.report.transactions) == 3
    assert _report(remote) == _report(local)
    assert remote.csv == local.csv
    assert found is not None
    assert list(log.runs) == [remote.metadata.run_id]


def test_a_service_wired_to_the_sidecar_holds_only_sidecar_clients(tmp_path: Path) -> None:
    _, handlers = _sidecar_log()
    with running_sidecar(handlers) as path, build_service(_config(tmp_path, sidecar_socket=path)) as svc:
        assert isinstance(svc.ocr, SidecarVisionOCR)
        assert svc.ocr.link.left is job_scope.remaining
        assert isinstance(svc.llm, SidecarLanguageModel)
        assert isinstance(svc.recorder, SidecarRunRecorder)
        assert isinstance(svc.runs, SidecarRunLookup)
        assert [type(c) for c in svc.checks] == [SidecarReadinessCheck]
        assert isinstance(svc.log_reset, SidecarLogResetter)
        assert isinstance(svc.cancels, SidecarRunCancels)
        assert svc.environment().ollama_version is None
    assert not (tmp_path / "out" / "ocr-reader.db").exists()


def test_a_missing_sidecar_stops_the_service_at_start(tmp_path: Path) -> None:
    with pytest.raises(OcrReaderError) as error:
        build_service(_config(tmp_path, sidecar_socket=tmp_path / "gone.sock"))
    assert error.value.code == "model_unavailable"


def test_the_socket_comes_from_the_environment_or_stays_unset() -> None:
    assert sidecar_socket_from({SOCKET_ENV: "/run/s.sock"}) == Path("/run/s.sock")
    assert sidecar_socket_from({SOCKET_ENV: ""}) is None
    assert sidecar_socket_from({}) is None


def test_a_sidecar_stopped_after_start_fails_the_parse_with_a_code_inside_the_limit(tmp_path: Path) -> None:
    _, handlers = _sidecar_log()
    with running_sidecar(handlers) as path:
        svc = build_service(_config(tmp_path, sidecar_socket=path))
    started = time.monotonic()
    with svc:
        result = svc.parse(_request())
    assert result.metadata.status == "failed"
    assert result.metadata.error_code == "model_unavailable"
    assert time.monotonic() - started < CLIENT_LIMIT_S


def test_a_stopped_sidecar_fails_the_parse_with_a_code_inside_the_limit() -> None:
    with tempfile.TemporaryDirectory(prefix="sc") as folder:
        link = SidecarLink(Path(folder) / "stopped.sock", time_limit_s=CLIENT_LIMIT_S)
        started = time.monotonic()
        result = _parse(SidecarVisionOCR(link))
    assert result.metadata.status == "failed"
    assert result.metadata.error_code == "model_unavailable"
    assert time.monotonic() - started < CLIENT_LIMIT_S
