from __future__ import annotations

from typing import Any

from domain.kernel.errors import InvalidRequest, code_of
from ops.frames import Frame

SOCKET_ENV = "OCR_SIDECAR_SOCKET"
DEFAULT_SOCKET = "/run/ocr-sidecar/sidecar.sock"

PING = "ping"
HELLO = "hello"
VISION_OCR = "vision_ocr"
LANGUAGE_MODEL = "language_model"
EVENT = "event"
RECORD_RUN = "record_run"
ADD_RUN = "add_run"
LOOKUP_RUN = "lookup_run"
READY = "ready"
ACTIVE_RUNS = "active_runs"
CANCEL_RUN = "cancel_run"
CANCEL_REQUESTED = "cancel_requested"
RESET_LOG = "reset_log"
QUERY = "query"
SERVICE_SEEN = "service_seen"
PRUNE = "prune"
OPS = frozenset(
    {
        PING,
        HELLO,
        VISION_OCR,
        LANGUAGE_MODEL,
        EVENT,
        RECORD_RUN,
        ADD_RUN,
        LOOKUP_RUN,
        READY,
        ACTIVE_RUNS,
        CANCEL_RUN,
        CANCEL_REQUESTED,
        RESET_LOG,
        QUERY,
        SERVICE_SEEN,
        PRUNE,
    }
)

OP_KEY = "op"
BODY_KEY = "body"
OK_KEY = "ok"
CODE_KEY = "code"
INPUT_SHA256_KEY = "input_sha256"
INPUT_BYTES_KEY = "input_bytes"
DEADLINE_KEY = "deadline_s"


def request(op: str, body: dict[str, Any] | None = None, payload: bytes = b"") -> Frame:
    return Frame({OP_KEY: op, BODY_KEY: body or {}}, payload)


def answer(body: dict[str, Any] | None = None, payload: bytes = b"") -> Frame:
    return Frame({OK_KEY: True, BODY_KEY: body or {}}, payload)


def refusal(code: str) -> Frame:
    return Frame({OK_KEY: False, CODE_KEY: str(code_of(code))})


def body_of(frame: Frame) -> dict[str, Any]:
    body = frame.header.get(BODY_KEY)
    if not isinstance(body, dict):
        raise InvalidRequest("the frame has no body")
    return body
