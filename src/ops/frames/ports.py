from __future__ import annotations

from typing import Protocol


class ByteSource(Protocol):
    def read(self, size: int, /) -> bytes: ...


class ByteSink(Protocol):
    def write(self, data: bytes, /) -> object: ...

    def flush(self) -> None: ...
