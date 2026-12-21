from __future__ import annotations

import contextlib
import socket
import tempfile
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from adapters.models.local import LocalVisionOCR
from adapters.sidecar.handlers import Handlers, model_door
from adapters.sidecar.serve import SidecarServer, start_sidecar
from application.ports import (
    EventSink,
    LanguageModel,
    LogResetter,
    ReadinessCheck,
    RunCancelStore,
    RunLookup,
    RunRecorder,
    VisionOCR,
)
from application.ports.fakes import FakeEventSink, FakeLanguageModel, FakeReadinessCheck, FakeRunLog
from ops.frames import Frame, FramesConfig, read_frame, write_frame
from tests.fakes import FakeProvider

MODEL_URL = "http://127.0.0.1:11434"


def fake_handlers(
    ocr: VisionOCR | None = None,
    llm: LanguageModel | None = None,
    *,
    time_limit_s: float = 5.0,
    events: EventSink | None = None,
    log: Any = None,
    checks: Sequence[ReadinessCheck] = (),
    cancels: RunCancelStore | None = None,
    resetter: LogResetter | None = None,
) -> Handlers:
    runs = log or FakeRunLog()
    spare = runs if isinstance(runs, FakeRunLog) else FakeRunLog()
    recorder: RunRecorder = runs
    lookup: RunLookup = runs
    return Handlers(
        door=model_door(MODEL_URL, time_limit_s=time_limit_s),
        ocr=ocr or LocalVisionOCR(FakeProvider()),  # type: ignore[arg-type]
        llm=llm or FakeLanguageModel([{"columns": []}]),
        events=events or FakeEventSink(),
        recorder=recorder,
        lookup=lookup,
        cancels=cancels or spare,
        resetter=resetter or spare,
        checks=list(checks) or [FakeReadinessCheck()],
    )


@contextmanager
def serving(handlers: Handlers | None = None, *, time_limit_s: float = 5.0) -> Iterator[SidecarServer]:
    with tempfile.TemporaryDirectory(prefix="sc") as folder:
        server = start_sidecar(Path(folder) / "s.sock", handlers or fake_handlers(), time_limit_s=time_limit_s)
        try:
            yield server
        finally:
            server.close()


@contextmanager
def running_sidecar(handlers: Handlers | None = None, *, time_limit_s: float = 5.0) -> Iterator[Path]:
    with serving(handlers, time_limit_s=time_limit_s) as server:
        yield server.path


def exchange(path: Path, *frames: Frame, config: FramesConfig | None = None, raw: bytes = b"") -> list[Frame]:
    sent, config = config or FramesConfig(), FramesConfig()
    found: list[Frame] = []
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as conn:
        conn.settimeout(5.0)
        conn.connect(str(path))
        with conn.makefile("rb") as source, conn.makefile("wb") as sink:
            if raw:
                sink.write(raw)
                sink.flush()
            for frame in frames:
                write_frame(sink, frame, sent)
            with contextlib.suppress(OSError):
                conn.shutdown(socket.SHUT_WR)
            while (answer := read_frame(source, config)) is not None:
                found.append(answer)
    return found
