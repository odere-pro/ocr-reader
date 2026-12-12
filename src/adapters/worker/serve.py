"""The worker loop: read a frame, parse it, write one frame. Stdout carries frames and nothing else.

``KILL_GRACE_S`` comes on top of the job's own limit, for code that never checks it. The job boundary: one bad
file never ends the worker. A return code of 0 means the host went away.
"""

from __future__ import annotations

import contextlib
import logging
import os
import signal
import sys
import threading
import time
import warnings
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any, BinaryIO, Protocol

from adapters.worker.frames import PROTOCOL, FrameError, Request, read_request, write_response
from adapters.worker.listen import accept_one
from application.pipeline import plain_name
from application.ports import ParseOptions, ParseRequest, ParseResult
from domain.errors import ConfigurationError, InvalidRequest, OcrReaderError, classify
from domain.export import host_csv
from domain.report import SCHEMA_VERSION

INTERFACE = "worker"
DEFAULT_TIMEOUT_S = 60.0
MAX_TIMEOUT_S = 300.0
KILL_GRACE_S = 5.0
MAX_JOBS = 50
ALIVE_EVERY_S = 5.0
ALIVE_FILE_ENV = "OCR_READER_ALIVE_FILE"
EXIT_BAD_FRAME = 65
EXIT_CONFIGURATION = 78


class Parser(Protocol):
    def parse(self, request: ParseRequest) -> ParseResult: ...


def _limit(request: Request) -> float:
    return min(request.options.timeout_s or DEFAULT_TIMEOUT_S, MAX_TIMEOUT_S)


@contextlib.contextmanager
def _killed_after(seconds: float):  # type: ignore[no-untyped-def]
    """The default SIGALRM action ends the process, also inside native code that holds the interpreter lock."""
    signal.signal(signal.SIGALRM, signal.SIG_DFL)
    signal.setitimer(signal.ITIMER_REAL, seconds)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)


def _head(request: Request) -> dict[str, Any]:
    return {"protocol": PROTOCOL, "id": request.id, "schema_version": SCHEMA_VERSION}


def _error(request: Request, exc: BaseException) -> dict[str, Any]:
    """A typed error keeps its code. The text of any other one can quote the document, so only its class is told."""
    typed = classify(exc)
    known = isinstance(exc, OcrReaderError)
    body = typed.to_dict() if known else {**typed.to_dict(), "message": type(exc).__name__}
    return _head(request) | {"ok": False, "error": body}


def _parse(service: Parser, request: Request, data: bytes) -> dict[str, Any]:
    options = ParseOptions(
        **request.options.model_dump(exclude={"timeout_s", "reply"}),
        timeout_s=_limit(request),
        use_agents=False,
        learn_recipes=False,
        keep_debug=False,
        use_cache=False,
    )
    result = service.parse(
        ParseRequest(data=data, filename=request.filename, options=options, interface=INTERFACE, trace_id=request.id)
    )
    metadata = result.metadata.model_dump(mode="json")
    metadata["recipe"].pop("location", None)
    if request.options.reply == "csv":
        return _head(request) | {
            "ok": result.ok,
            "csv": host_csv(result.report, plain_name(request.filename)),
            "metadata": metadata,
            "source_columns": result.report.source_columns,
            "pending_rows": result.report.pending_rows,
        }
    return _head(request) | {
        "ok": result.ok,
        "report": result.report.model_dump(mode="json"),
        "metadata": metadata,
        "csv": result.csv,
    }


def answer(service: Parser, request: Request, data: bytes) -> dict[str, Any]:
    if request.op == "hello":
        return _head(request) | {"ok": True}
    try:
        if not data:
            return _error(request, InvalidRequest("parse needs a file"))
        with _killed_after(_limit(request) + KILL_GRACE_S):
            return _parse(service, request, data)
    except ConfigurationError:
        raise
    except Exception as exc:
        return _error(request, exc)


def serve(service: Parser, source: BinaryIO, sink: BinaryIO, *, max_bytes: int, max_jobs: int = MAX_JOBS) -> int:
    """Answer frames until the source ends or ``max_jobs`` files are parsed."""
    jobs = 0
    while jobs < max_jobs:
        frame = read_request(source, max_bytes)
        if frame is None:
            break
        request, data = frame
        write_response(sink, answer(service, request, data))
        jobs += request.op == "parse"
    return 0


def _private_streams() -> tuple[BinaryIO, BinaryIO, Callable[[str], None]]:
    """(source, sink, say). Descriptors 1 and 2 then lead nowhere, so a library that prints cannot break a frame or
    write document text to a log; only ``say`` reaches the real stderr, with fixed words."""
    source = os.fdopen(os.dup(0), "rb")
    sink = os.fdopen(os.dup(1), "wb")
    err = os.dup(2)
    null = os.open(os.devnull, os.O_RDWR)
    for fd in (0, 1, 2):
        os.dup2(null, fd)
    os.close(null)

    def say(text: str) -> None:
        with contextlib.suppress(OSError):
            os.write(err, f"ocr-reader worker: {text}\n".encode())

    return source, sink, say


def _heartbeat(path: Path) -> None:
    while True:
        with contextlib.suppress(OSError):
            path.touch()
        time.sleep(ALIVE_EVERY_S)


def _socket_path(argv: Sequence[str]) -> Path | None:
    """The path of ``--listen PATH``; None for frames on stdin and stdout."""
    if not argv:
        return None
    if len(argv) != 2 or argv[0] != "--listen" or not Path(argv[1]).is_absolute():
        raise ConfigurationError("usage: worker [--listen ABSOLUTE_PATH]")
    return Path(argv[1])


def main(argv: Sequence[str] | None = None) -> int:
    source, sink, say = _private_streams()
    logging.disable(logging.CRITICAL)
    warnings.simplefilter("ignore")
    if alive := os.environ.get(ALIVE_FILE_ENV):
        threading.Thread(target=_heartbeat, args=(Path(alive),), daemon=True).start()
    try:
        from wiring import ReaderConfig, build_worker_service

        path = _socket_path(sys.argv[1:] if argv is None else argv)
        config = ReaderConfig()
        service = build_worker_service(config)
        say("ready")
        if path is not None:
            source, sink = accept_one(path)
        return serve(service, source, sink, max_bytes=config.max_bytes)
    except FrameError as exc:
        say(f"stopped: {exc}")
        return EXIT_BAD_FRAME
    except (BrokenPipeError, ConnectionResetError):
        return 0
    except Exception as exc:
        say(f"stopped: {type(exc).__name__}")
        return EXIT_CONFIGURATION
    finally:
        with contextlib.suppress(Exception):
            sink.close()
        sys.stdout = sys.stderr = open(os.devnull, "w")  # noqa: SIM115  (interpreter shutdown flushes them)
