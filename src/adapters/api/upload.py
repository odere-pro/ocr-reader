from __future__ import annotations

import re
from collections.abc import AsyncIterator

from fastapi import Request, UploadFile

from domain.kernel.errors import FileTooLarge

CHUNK = 1024 * 1024
TRACE_ID = re.compile(r"^[\x21-\x7e]{1,256}$")


def too_large(limit: int) -> FileTooLarge:
    return FileTooLarge(f"upload is over the limit of {limit} bytes")


async def read_upload(file: UploadFile, limit: int) -> bytes:
    parts: list[bytes] = []
    total = 0
    while chunk := await file.read(CHUNK):
        total += len(chunk)
        if total > limit:
            raise too_large(limit)
        parts.append(chunk)
    return b"".join(parts)


async def read_body(request: Request, limit: int) -> bytes:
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
    base = (name or "").replace("\\", "/").rsplit("/", 1)[-1].strip()
    return base or "upload"


def trace_id(request: Request) -> str | None:
    for header in ("x-request-id", "traceparent"):
        value = request.headers.get(header, "").strip()
        if value and TRACE_ID.match(value):
            return value
    return None
