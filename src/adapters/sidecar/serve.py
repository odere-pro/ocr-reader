from __future__ import annotations

import contextlib
import os
import socketserver
import stat
import threading
import time
from pathlib import Path
from typing import Any

from adapters.sidecar.handlers import Handlers
from adapters.sidecar.wire import HELLO, OP_KEY, refusal
from domain.kernel.errors import Code
from ops.frames import ByteSink, ByteSource, Frame, FrameError, FramesConfig, read_frame, write_frame
from ops.secure import OsPathStat, SecureConfig, check_socket

SOCKET_UMASK = 0o117
SOCKET_MODE = 0o660
POLL_S = 0.2


def _send(sink: ByteSink, frame: Frame, config: FramesConfig) -> bool:
    try:
        write_frame(sink, frame, config)
    except OSError:
        return False
    return True


def _next(source: ByteSource, sink: ByteSink, config: FramesConfig) -> Frame | None:
    try:
        return read_frame(source, config)
    except FrameError as exc:
        _send(sink, refusal(exc.code), config)
    except OSError:
        pass
    return None


def converse(handlers: Handlers, source: ByteSource, sink: ByteSink, config: FramesConfig) -> None:
    greeted = False
    while (frame := _next(source, sink, config)) is not None:
        if not greeted and frame.header.get(OP_KEY) != HELLO:
            _send(sink, refusal(Code.INVALID_REQUEST), config)
            return
        greeted = True
        if not _send(sink, handlers.answer(frame), config):
            return


class _Server(socketserver.ThreadingUnixStreamServer):
    daemon_threads = True
    block_on_close = False

    def __init__(self, *args: Any, drain_s: float, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.drain_s, self.lock = drain_s, threading.Lock()
        self.open_calls: set[threading.Thread] = set()

    def process_request_thread(self, request: Any, client_address: Any) -> None:
        with self.lock:
            self.open_calls.add(threading.current_thread())
        try:
            super().process_request_thread(request, client_address)
        finally:
            with self.lock:
                self.open_calls.discard(threading.current_thread())

    def server_close(self) -> None:
        super().server_close()
        deadline = time.monotonic() + self.drain_s
        with self.lock:
            calls = list(self.open_calls)
        for call in calls:
            call.join(max(0.0, deadline - time.monotonic()))


class SidecarServer:
    def __init__(self, path: Path, handlers: Handlers, *, time_limit_s: float, frames: FramesConfig) -> None:
        self.path = path
        limit = time_limit_s

        class _Connection(socketserver.StreamRequestHandler):
            timeout = limit

            def handle(self) -> None:
                converse(handlers, self.rfile, self.wfile, frames)

        self._server = _Server(str(path), _Connection, bind_and_activate=False, drain_s=limit)
        self._thread = threading.Thread(target=self._server.serve_forever, args=(POLL_S,), daemon=True)

    def start(self, secure: SecureConfig) -> SidecarServer:
        _remove_old(self.path)
        before = os.umask(SOCKET_UMASK)
        try:
            self._server.server_bind()
            os.chmod(self.path, SOCKET_MODE)
            check_socket(str(self.path), secure, OsPathStat())
            self._server.server_activate()
        except Exception:
            self._server.server_close()
            raise
        finally:
            os.umask(before)
        self._thread.start()
        return self

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()
        self._thread.join()
        with contextlib.suppress(OSError):
            self.path.unlink()


def _remove_old(path: Path) -> None:
    with contextlib.suppress(FileNotFoundError):
        if stat.S_ISSOCK(path.lstat().st_mode):
            path.unlink()


def start_sidecar(
    path: Path,
    handlers: Handlers,
    *,
    time_limit_s: float,
    frames: FramesConfig | None = None,
    secure: SecureConfig | None = None,
) -> SidecarServer:
    server = SidecarServer(path, handlers, time_limit_s=time_limit_s, frames=frames or FramesConfig())
    return server.start(secure or SecureConfig(socket_mode=SOCKET_MODE, socket_uid=os.getuid()))
