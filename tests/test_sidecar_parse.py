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
from adapters.sidecar_client import SidecarLink, SidecarVisionOCR
from application.ports import ParseRequest, ParseResult, VisionOCR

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


def test_a_stopped_sidecar_fails_the_parse_with_a_code_inside_the_limit() -> None:
    with tempfile.TemporaryDirectory(prefix="sc") as folder:
        link = SidecarLink(Path(folder) / "stopped.sock", time_limit_s=CLIENT_LIMIT_S)
        started = time.monotonic()
        result = _parse(SidecarVisionOCR(link))
    assert result.metadata.status == "failed"
    assert result.metadata.error_code == "model_unavailable"
    assert time.monotonic() - started < CLIENT_LIMIT_S
