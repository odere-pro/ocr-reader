"""Server logs into the run store's ``events`` table. Document content never gets in: see ``safe_message``.

Access logs show method, path and status: ids only, no file names. A log line must never break a request.
"""

from __future__ import annotations

import logging
import sys
from typing import Any, Protocol

ACCESS_LOGGERS = frozenset({"uvicorn.access"})
MAX_MESSAGE = 300


class Sink(Protocol):
    def emit(self, event: str, **fields: Any) -> None: ...


def safe_message(record: logging.LogRecord) -> str:
    """The message template without its arguments; an access line is formatted, with its query cut off. A crash is
    its class only: its text and traceback can quote a cell."""
    if record.name in ACCESS_LOGGERS and isinstance(record.args, tuple) and len(record.args) >= 5:
        _, method, path, _, status = record.args[:5]
        text = f"{method} {str(path).split('?')[0]} {status}"
    else:
        text = str(record.msg) if isinstance(record.msg, str) else type(record.msg).__name__
    if record.exc_info and record.exc_info[0] is not None:
        text = f"{text.splitlines()[0] if text else ''} [{record.exc_info[0].__name__}]"
    return text[:MAX_MESSAGE]


class EventLogHandler(logging.Handler):
    def __init__(self, sink: Sink) -> None:
        super().__init__(logging.INFO)
        self.sink = sink

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self.sink.emit(
                f"log.{record.name}", level=record.levelname.lower(), message=safe_message(record), origin="server"
            )
        except Exception:
            self.handleError(record)

    def handleError(self, record: logging.LogRecord) -> None:
        if sys.stderr is not None:
            sys.stderr.write("log line not stored\n")
