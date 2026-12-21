from __future__ import annotations

import os
import stat
import threading
from pathlib import Path
from typing import Any

import pytest

from adapters.sidecar.handlers import left_of
from adapters.sidecar.run import EXIT_CONFIGURATION, EXIT_UNAVAILABLE, main
from adapters.sidecar.tests.running import exchange, fake_handlers, running_sidecar, serving
from adapters.sidecar.wire import (
    CODE_KEY,
    HELLO,
    LANGUAGE_MODEL,
    LOOKUP_RUN,
    OK_KEY,
    PING,
    READY,
    RECORD_RUN,
    VISION_OCR,
    body_of,
    request,
)
from application.ports import OCRResult, PageImage, RepairContext
from domain.kernel.errors import InvalidRequest, ModelUnavailable
from ops.frames import FramesConfig

pytestmark = pytest.mark.req("REQ-28")

HELLO_FRAME = request(HELLO)
PAGE = {"page": {"number": 1, "text_layer": "", "capture": "scan", "tag": "page"}, "model": "m"}


class SlowOCR:
    def __init__(self, seconds: float) -> None:
        self.seconds, self.calls = seconds, 0
        self.gate, self.started = threading.Event(), threading.Event()

    def transcribe(self, page: PageImage, *, model: str, repair_context: RepairContext | None = None) -> OCRResult:
        self.calls += 1
        self.started.set()
        self.gate.wait(self.seconds)
        return OCRResult(markdown="| a |\n", model=model, seconds=self.seconds)


class DownOCR:
    def transcribe(self, page: PageImage, *, model: str, repair_context: RepairContext | None = None) -> OCRResult:
        raise ModelUnavailable("down")


def _codes(found: list[Any]) -> list[Any]:
    return [frame.header.get(CODE_KEY) if frame.header.get(OK_KEY) is not True else "ok" for frame in found]


def test_a_ping_after_hello_gets_a_pong() -> None:
    with running_sidecar() as path:
        found = exchange(path, HELLO_FRAME, request(PING))
    assert _codes(found) == ["ok", "ok"]
    assert body_of(found[1]) == {"pong": True}


def test_an_op_before_hello_is_refused_and_the_connection_ends() -> None:
    with running_sidecar() as path:
        assert _codes(exchange(path, request(PING))) == ["invalid_request"]


def test_an_unknown_op_and_a_bad_body_give_a_code_and_the_sidecar_goes_on() -> None:
    with running_sidecar() as path:
        found = exchange(path, HELLO_FRAME, request("format_disk"), request(RECORD_RUN, {"meta": 3}), request(PING))
    assert _codes(found) == ["ok", "invalid_request", "invalid_request", "ok"]


def test_a_bad_frame_gives_a_code_not_a_crash() -> None:
    with running_sidecar() as path:
        assert _codes(exchange(path, raw=b"\x00\x00\x00\x02{]")) == ["invalid_request"]
        assert _codes(exchange(path, HELLO_FRAME)) == ["ok"]


def test_another_protocol_version_gives_protocol_mismatch() -> None:
    with running_sidecar() as path:
        found = exchange(path, HELLO_FRAME, config=FramesConfig(version=2))
    assert _codes(found) == ["protocol_mismatch"]


def test_a_page_and_a_text_call_go_through_the_model_door() -> None:
    with running_sidecar() as path:
        page, text = exchange(
            path,
            HELLO_FRAME,
            request(VISION_OCR, PAGE, b"png"),
            request(LANGUAGE_MODEL, {"model": "m", "system": "s", "prompt": "p", "schema": {}}),
        )[1:]
    assert "Revenue" in body_of(page)["result"]["markdown"]
    assert body_of(text) == {"answer": {"columns": []}}


def test_a_model_code_comes_back_unchanged() -> None:
    with running_sidecar(fake_handlers(DownOCR())) as path:
        found = exchange(path, HELLO_FRAME, request(VISION_OCR, PAGE, b"png"))
    assert _codes(found) == ["ok", "model_unavailable"]


def test_a_slow_model_gives_timeout_inside_the_limit_with_one_call() -> None:
    slow = SlowOCR(5.0)
    with running_sidecar(fake_handlers(slow, time_limit_s=0.3)) as path:
        found = exchange(path, HELLO_FRAME, request(VISION_OCR, PAGE, b"png"))
        slow.gate.set()
    assert _codes(found) == ["ok", "timeout"]
    assert slow.calls == 1


def test_runs_are_recorded_and_found_and_ready_names_each_check() -> None:
    meta = {"run_id": "r1", "status": "ok"}
    with running_sidecar() as path:
        found = exchange(
            path,
            HELLO_FRAME,
            request(RECORD_RUN, {"meta": meta}),
            request(LOOKUP_RUN, {"run_id": "r1"}),
            request(READY),
        )
    assert body_of(found[2]) == {"run": meta}
    assert body_of(found[3]) == {"detail": "fake: ok"}


def test_the_socket_is_a_socket_with_mode_0660() -> None:
    with serving() as server:
        found = os.stat(server.path)
    assert stat.S_ISSOCK(found.st_mode)
    assert stat.S_IMODE(found.st_mode) == 0o660


@pytest.mark.skipif(os.geteuid() == 0, reason="root passes every file mode")
def test_a_client_with_the_other_bits_of_the_socket_mode_cannot_connect() -> None:
    with serving() as server:
        other_bits = stat.S_IMODE(os.stat(server.path).st_mode) & 0o007
        os.chmod(server.path, other_bits << 6)
        with pytest.raises(PermissionError):
            exchange(server.path, HELLO_FRAME, request(PING))


def test_close_drains_an_open_call() -> None:
    slow = SlowOCR(0.3)
    found: list[Any] = []
    with serving(fake_handlers(slow, time_limit_s=2.0)) as server:
        caller = threading.Thread(
            target=lambda: found.extend(exchange(server.path, HELLO_FRAME, request(VISION_OCR, PAGE, b"png")))
        )
        caller.start()
        assert slow.started.wait(5.0)
    caller.join(5.0)
    assert _codes(found) == ["ok", "ok"]


def test_ping_mode_exits_69_when_no_sidecar_listens(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OCR_SIDECAR_SOCKET", str(tmp_path / "missing.sock"))
    assert main(["--ping"]) == EXIT_UNAVAILABLE


def test_ping_mode_exits_0_when_the_sidecar_answers(monkeypatch: pytest.MonkeyPatch) -> None:
    with running_sidecar() as path:
        monkeypatch.setenv("OCR_SIDECAR_SOCKET", str(path))
        assert main(["--ping"]) == 0


def test_an_unknown_argument_exits_78() -> None:
    assert main(["--serve-forever"]) == EXIT_CONFIGURATION


@pytest.mark.parametrize("left", [-1.0, "soon", float("nan"), True])
def test_a_deadline_that_is_not_a_time_is_an_invalid_request(left: object) -> None:
    with pytest.raises(InvalidRequest):
        left_of({"deadline_s": left})


def test_no_deadline_leaves_the_sidecar_limit() -> None:
    assert left_of({}) is None
    assert left_of({"deadline_s": 2}) == 2.0


class BrokenCheck:
    def __init__(self, name: str) -> None:
        self.name = name

    def check(self) -> str:
        raise RuntimeError("unreachable")


@pytest.mark.parametrize(("name", "code"), [("model_server", "model_unavailable"), ("run_db", "storage_error")])
def test_a_failing_ready_check_gives_its_code_and_not_internal(name: str, code: str) -> None:
    with running_sidecar(fake_handlers(checks=[BrokenCheck(name)])) as path:
        found = exchange(path, HELLO_FRAME, request(READY))
    assert _codes(found) == ["ok", code]


def test_close_stops_waiting_for_a_stuck_call_at_the_time_limit() -> None:
    import time
    from dataclasses import replace

    from adapters.sidecar.wire import QUERY

    stuck, release = threading.Event(), threading.Event()

    def hang(body: dict[str, Any], payload: bytes) -> dict[str, Any]:
        stuck.set()
        release.wait(30.0)
        return {}

    handlers = replace(fake_handlers(time_limit_s=0.5), extra={QUERY: hang})
    with serving(handlers, time_limit_s=0.5) as server:
        caller = threading.Thread(target=lambda: exchange(server.path, HELLO_FRAME, request(QUERY, {})), daemon=True)
        caller.start()
        assert stuck.wait(5.0)
        start = time.monotonic()
    waited = time.monotonic() - start
    release.set()
    assert waited < 2.0
