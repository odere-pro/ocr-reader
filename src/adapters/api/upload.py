"""Request plumbing: size-limited reads, client file names, trace ids.

``TRACE_ID`` has the same shape that ``ParseRequest.trace_id`` accepts.
"""

from __future__ import annotations

import re
from collections.abc import AsyncIterator

from fastapi import Request, UploadFile

from domain.errors import FileTooLarge

CHUNK = 1024 * 1024
TRACE_ID = re.compile(r"^[\x21-\x7e]{1,256}$")


def too_large(limit: int) -> FileTooLarge:
    return FileTooLarge(f"upload is over the limit of {limit} bytes")


async def read_upload(file: UploadFile, limit: int) -> bytes:
    """The upload's bytes, refusing more than ``limit`` (the multipart parser has already spooled it to a temp file)."""
    parts: list[bytes] = []
    total = 0
    while chunk := await file.read(CHUNK):
        total += len(chunk)
        if total > limit:
            raise too_large(limit)
        parts.append(chunk)
    return b"".join(parts)


async def read_body(request: Request, limit: int) -> bytes:
    """The raw request body, stopping as soon as it passes ``limit``."""
    stream: AsyncIterator[bytes] = request.stream()
    parts: list[bytes] = []
    total = 0
    async for chunk in stream:
        total += len(chunk)
        if total > limit:
            raise too_large(limit)
        parts.append(chunk)
    return b"".join(parts)


def safe_filename(name: str | None) -> str:
    """Only the last path component of the client's file name (no directories, either separator)."""
    base = (name or "").replace("\\", "/").rsplit("/", 1)[-1].strip()
    return base or "upload"


def trace_id(request: Request) -> str | None:
    """``X-Request-ID``, else ``traceparent``; None when absent or not a printable token."""
    for header in ("x-request-id", "traceparent"):
        value = request.headers.get(header, "").strip()
        if value and TRACE_ID.match(value):
            return value
    return None
