from __future__ import annotations

import tempfile
import threading
import time
from pathlib import Path

import pytest

from adapters.sidecar.tests.running import fake_handlers, running_sidecar
from adapters.sidecar_client import SidecarLink, SidecarReadinessCheck, SidecarVisionOCR
from application.ports import OCRResult, PageImage, RepairContext
from domain.kernel.errors import ConfigurationError, OcrReaderError
from ops.frames import FramesConfig

pytestmark = pytest.mark.req("REQ-28")

PAGE = PageImage(number=1, image_png=b"png")


class SlowOCR:
    def __init__(self) -> None:
        self.calls = 0
        self.gate = threading.Event()

    def transcribe(self, page: PageImage, *, model: str, repair_context: RepairContext | None = None) -> OCRResult:
        self.calls += 1
        self.gate.wait(5.0)
        return OCRResult(markdown="", model=model, seconds=0.0)


def _code(error: pytest.ExceptionInfo[OcrReaderError]) -> str:
    return str(error.value.code)


def test_hello_passes_on_the_same_version() -> None:
    with running_sidecar() as path:
        SidecarLink(path).hello()
        assert SidecarLink(path).ping() is True


def test_another_version_fails_at_hello_with_protocol_mismatch() -> None:
    with running_sidecar() as path, pytest.raises(ConfigurationError) as error:
        SidecarLink(path, frames=FramesConfig(version=2)).hello()
    assert _code(error) == "protocol_mismatch"


def test_a_missing_sidecar_gives_model_unavailable_at_once() -> None:
    with tempfile.TemporaryDirectory(prefix="sc") as folder:
        link = SidecarLink(Path(folder) / "gone.sock", time_limit_s=5.0)
        started = time.monotonic()
        with pytest.raises(OcrReaderError) as error:
            SidecarVisionOCR(link).transcribe(PAGE, model="m")
    assert _code(error) == "model_unavailable"
    assert time.monotonic() - started < 1.0
    assert link.ping() is False


def test_a_slow_model_gives_timeout_with_one_call_and_no_second_try() -> None:
    slow = SlowOCR()
    with running_sidecar(fake_handlers(slow, time_limit_s=0.3)) as path:
        started = time.monotonic()
        with pytest.raises(OcrReaderError) as error:
            SidecarVisionOCR(SidecarLink(path, time_limit_s=5.0)).transcribe(PAGE, model="m")
        elapsed = time.monotonic() - started
        slow.gate.set()
    assert _code(error) == "timeout"
    assert elapsed < 2.0
    assert slow.calls == 1


def test_a_late_sidecar_gives_timeout_at_the_client_limit() -> None:
    slow = SlowOCR()
    with running_sidecar(fake_handlers(slow, time_limit_s=5.0)) as path:
        started = time.monotonic()
        with pytest.raises(OcrReaderError) as error:
            SidecarVisionOCR(SidecarLink(path, time_limit_s=0.3)).transcribe(PAGE, model="m")
        elapsed = time.monotonic() - started
        slow.gate.set()
    assert _code(error) == "timeout"
    assert elapsed < 2.0
    assert slow.calls == 1


def test_ready_gives_the_detail_of_each_sidecar_check() -> None:
    with running_sidecar() as path:
        check = SidecarReadinessCheck(SidecarLink(path))
        assert (check.name, check.check()) == ("sidecar", "fake: ok")
