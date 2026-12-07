"""Frames on a byte stream: a 4-byte big-endian length, that many bytes of JSON, then ``size`` raw bytes of file.

A frame that cannot be read ends the worker: after one, where the next frame starts is a guess.
"""

from __future__ import annotations

import json
import struct
from typing import Any, BinaryIO, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

PROTOCOL = 1
MAX_HEADER_BYTES = 64 * 1024
MAX_RESPONSE_BYTES = 256 * 1024 * 1024
_LENGTH = struct.Struct(">I")


class FrameError(Exception):
    """The stream does not hold a valid frame. The message never quotes what was read."""


class WorkerOptions(BaseModel):
    """The ``ParseOptions`` a host may set."""

    model_config = ConfigDict(extra="forbid")

    pages: str | None = Field(default=None, max_length=200)
    day_first: bool = True
    default_currency: str | None = Field(default=None, pattern=r"^[A-Z]{3}$")
    timeout_s: float | None = Field(default=None, gt=0)
    reply: Literal["report", "csv"] = "report"


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid")

    protocol: Literal[1]
    id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")
    op: Literal["hello", "parse"]
    size: int = Field(default=0, ge=0)
    filename: str = Field(default="statement", min_length=1, max_length=255)
    options: WorkerOptions = Field(default_factory=WorkerOptions)


def _read(stream: BinaryIO, size: int, *, or_eof: bool = False) -> bytes | None:
    """Exactly ``size`` bytes; None at the end of the stream before the first one, if ``or_eof``."""
    data = bytearray()
    while len(data) < size:
        chunk = stream.read(size - len(data))
        if not chunk:
            if or_eof and not data:
                return None
            raise FrameError("the stream ended inside a frame")
        data += chunk
    return bytes(data)


def read_request(stream: BinaryIO, max_bytes: int) -> tuple[Request, bytes] | None:
    """The next request and its file bytes; None at the end of the stream."""
    prefix = _read(stream, _LENGTH.size, or_eof=True)
    if prefix is None:
        return None
    length = _LENGTH.unpack(prefix)[0]
    if not 0 < length <= MAX_HEADER_BYTES:
        raise FrameError("the header length is out of range")
    header = _read(stream, length)
    try:
        request = Request.model_validate_json(header or b"")
    except (ValidationError, ValueError) as exc:
        raise FrameError("the header is not a valid request") from exc
    if request.size > max_bytes:
        raise FrameError("the file is over the size limit")
    return request, _read(stream, request.size) or b""


def write_response(stream: BinaryIO, payload: dict[str, Any]) -> None:
    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode()
    if len(body) > MAX_RESPONSE_BYTES:
        raise FrameError("the response is over the size limit")
    stream.write(_LENGTH.pack(len(body)) + body)
    stream.flush()
