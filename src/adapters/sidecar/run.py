from __future__ import annotations

import contextlib
import os
import signal
import socket
import sys
import threading
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from adapters.sidecar.serve import SidecarServer, start_sidecar
from adapters.sidecar.settings import SidecarSettings
from adapters.sidecar.wire import DEFAULT_SOCKET, HELLO, OK_KEY, PING, SOCKET_ENV, request
from ops.frames import FrameError, FramesConfig, read_frame, write_frame

EXIT_OK = 0
EXIT_UNAVAILABLE = 69
EXIT_CONFIGURATION = 78
PING_LIMIT_S = 5.0
PING_FLAG = "--ping"
CONFIG_ENV = "OCR_READER_CONFIG"
ROUTER_KEY_ENV = "ROUTER_API_KEY"


def _say(text: str) -> None:
    with contextlib.suppress(OSError):
        sys.stderr.write(f"ocr-reader sidecar: {text}\n")
        sys.stderr.flush()


def _answered(path: Path) -> bool:
    config = FramesConfig()
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as conn:
        conn.settimeout(PING_LIMIT_S)
        conn.connect(str(path))
        with conn.makefile("rb") as source, conn.makefile("wb") as sink:
            for op in (HELLO, PING):
                write_frame(sink, request(op), config)
                found = read_frame(source, config)
                if found is None or found.header.get(OK_KEY) is not True:
                    return False
    return True


def ping(path: Path) -> int:
    try:
        return EXIT_OK if _answered(path) else EXIT_UNAVAILABLE
    except (OSError, FrameError):
        return EXIT_UNAVAILABLE


def _start(path: Path) -> tuple[SidecarServer, list[Callable[[], Any]]]:
    from adapters.sidecar.build import build_sidecar

    named = os.environ.get(CONFIG_ENV)
    settings = SidecarSettings.from_toml(named) if named else SidecarSettings()
    sidecar = build_sidecar(settings, {ROUTER_KEY_ENV: os.environ.get(ROUTER_KEY_ENV, "")})
    return start_sidecar(path, sidecar.handlers, time_limit_s=sidecar.time_limit_s), sidecar.closers


def serve_until_stopped(server: SidecarServer, stop: threading.Event) -> int:
    for number in (signal.SIGTERM, signal.SIGINT):
        signal.signal(number, lambda *_: stop.set())
    stop.wait()
    server.close()
    return EXIT_OK


def main(argv: Sequence[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    path = Path(os.environ.get(SOCKET_ENV) or DEFAULT_SOCKET)
    if args == [PING_FLAG]:
        return ping(path)
    if args:
        _say(f"usage: python -m adapters.sidecar [{PING_FLAG}]")
        return EXIT_CONFIGURATION
    try:
        server, closers = _start(path)
    except Exception as exc:
        _say(f"stopped: {type(exc).__name__}")
        return EXIT_CONFIGURATION
    _say("ready")
    try:
        return serve_until_stopped(server, threading.Event())
    finally:
        for close in closers:
            with contextlib.suppress(Exception):
                close()
