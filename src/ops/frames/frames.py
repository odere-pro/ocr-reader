from __future__ import annotations

import io
import json
import struct
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ops.frames.codes import BAD_FRAME, FRAME_TOO_LARGE, PROTOCOL_MISMATCH
from ops.frames.config import FramesConfig
from ops.frames.errors import FrameError
from ops.frames.ports import ByteSink, ByteSource

VERSION_KEY = "version"
SIZE_KEY = "size"
_LENGTH = struct.Struct(">I")


@dataclass(frozen=True)
class Frame:
    header: Mapping[str, Any]
    payload: bytes = b""


def _header_bytes(frame: Frame, config: FramesConfig) -> bytes:
    if VERSION_KEY in frame.header or SIZE_KEY in frame.header:
        raise FrameError(BAD_FRAME)
    header = {**frame.header, VERSION_KEY: config.version, SIZE_KEY: len(frame.payload)}
    try:
        text = json.dumps(header, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise FrameError(BAD_FRAME) from exc
    return text.encode("utf-8")


def encode(frame: Frame, config: FramesConfig) -> bytes:
    if len(frame.payload) > config.max_payload_bytes:
        raise FrameError(FRAME_TOO_LARGE)
    raw = _header_bytes(frame, config)
    if len(raw) > config.max_header_bytes:
        raise FrameError(FRAME_TOO_LARGE)
    return _LENGTH.pack(len(raw)) + raw + frame.payload


def write_frame(sink: ByteSink, frame: Frame, config: FramesConfig) -> None:
    sink.write(encode(frame, config))
    sink.flush()


def _read(source: ByteSource, size: int) -> bytes:
    data = bytearray()
    while len(data) < size:
        chunk = source.read(size - len(data))
        if not chunk:
            raise FrameError(BAD_FRAME)
        data += chunk
    return bytes(data)


def _parse(raw: bytes, config: FramesConfig) -> dict[str, Any]:
    try:
        header = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise FrameError(BAD_FRAME) from exc
    if not isinstance(header, dict):
        raise FrameError(BAD_FRAME)
    version = header.pop(VERSION_KEY, None)
    if type(version) is not int or version != config.version:
        raise FrameError(PROTOCOL_MISMATCH)
    size = header.get(SIZE_KEY)
    if type(size) is not int or size < 0:
        raise FrameError(BAD_FRAME)
    if size > config.max_payload_bytes:
        raise FrameError(FRAME_TOO_LARGE)
    return header


def read_frame(source: ByteSource, config: FramesConfig) -> Frame | None:
    first = source.read(_LENGTH.size)
    if not first:
        return None
    prefix = first + _read(source, _LENGTH.size - len(first))
    length = _LENGTH.unpack(prefix)[0]
    if length == 0:
        raise FrameError(BAD_FRAME)
    if length > config.max_header_bytes:
        raise FrameError(FRAME_TOO_LARGE)
    header = _parse(_read(source, length), config)
    size = header.pop(SIZE_KEY)
    return Frame(header, _read(source, size))


def decode(data: bytes, config: FramesConfig) -> Frame:
    source = io.BytesIO(data)
    frame = read_frame(source, config)
    if frame is None or source.read(1):
        raise FrameError(BAD_FRAME)
    return frame
