from __future__ import annotations

import socket
from collections.abc import Callable
from pathlib import Path
from typing import Any, BinaryIO

from adapters.sidecar.wire import CODE_KEY, DEADLINE_KEY, HELLO, OK_KEY, OP_KEY, PING, request
from domain.kernel.errors import (
    Code,
    ConfigurationError,
    InvalidRequest,
    JobTimeout,
    ModelCallFailed,
    ModelNotEvaluated,
    ModelUnavailable,
    OcrReaderError,
    StorageFailed,
    UntrustedServer,
    code_of,
)
from ops.frames import Frame, FrameError, FramesConfig, read_frame, write_frame

DEFAULT_TIME_LIMIT_S = 660.0
MARGIN_S = 1.0
_TYPED: tuple[type[OcrReaderError], ...] = (
    InvalidRequest,
    JobTimeout,
    ModelCallFailed,
    ModelNotEvaluated,
    ModelUnavailable,
    StorageFailed,
    UntrustedServer,
)
_BY_CODE = {kind.code: kind for kind in _TYPED} | {Code.PROTOCOL_MISMATCH: ConfigurationError}


def error_for(code: str) -> OcrReaderError:
    known = code_of(code)
    return _BY_CODE.get(known, OcrReaderError)(f"sidecar call failed: {known}", code=known)


class SidecarLink:
    def __init__(
        self,
        path: Path | str,
        *,
        time_limit_s: float = DEFAULT_TIME_LIMIT_S,
        frames: FramesConfig | None = None,
        left: Callable[[], float | None] = lambda: None,
    ) -> None:
        self.path, self.time_limit_s = Path(path), time_limit_s
        self.frames, self.left = frames or FramesConfig(), left

    def hello(self) -> None:
        self.call(HELLO, down=ModelUnavailable)

    def ping(self) -> bool:
        try:
            self.call(PING, down=ModelUnavailable)
        except OcrReaderError:
            return False
        return True

    def wait_s(self, left_s: float | None) -> float:
        if left_s is None:
            return self.time_limit_s
        return min(self.time_limit_s, max(0.0, left_s) + MARGIN_S)

    def call(
        self,
        op: str,
        body: dict[str, Any] | None = None,
        payload: bytes = b"",
        *,
        down: type[OcrReaderError],
        timed: bool = False,
    ) -> Frame:
        sent, left_s = dict(body or {}), self.left() if timed else None
        if left_s is not None:
            sent[DEADLINE_KEY] = max(0.0, left_s)
        wait = self.wait_s(left_s)
        try:
            return self._call(request(op, sent, payload), wait)
        except TimeoutError as exc:
            raise JobTimeout(f"the sidecar gave no answer to {op} in {wait:.1f}s") from exc
        except FrameError as exc:
            raise error_for(exc.code) from exc
        except OSError as exc:
            raise down(f"the sidecar is not reachable for {op}: {type(exc).__name__}") from exc

    def _call(self, frame: Frame, wait: float) -> Frame:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as conn:
            conn.settimeout(wait)
            conn.connect(str(self.path))
            with conn.makefile("rb") as source, conn.makefile("wb") as sink:
                if frame.header.get(OP_KEY) != HELLO:
                    self._exchange(source, sink, request(HELLO))
                return self._exchange(source, sink, frame)

    def _exchange(self, source: BinaryIO, sink: BinaryIO, frame: Frame) -> Frame:
        write_frame(sink, frame, self.frames)
        found = read_frame(source, self.frames)
        if found is None:
            raise ConnectionResetError("the sidecar closed the connection")
        if found.header.get(OK_KEY) is not True:
            raise error_for(str(found.header.get(CODE_KEY)))
        return found
