from __future__ import annotations


class FakeStream:
    def __init__(self, chunk: int = 1) -> None:
        self.chunk = chunk
        self.buffer = bytearray()
        self.flushes = 0
        self.closed = False

    def write(self, data: bytes, /) -> int:
        self.buffer += data
        return len(data)

    def flush(self) -> None:
        self.flushes += 1

    def close(self) -> None:
        self.closed = True

    def read(self, size: int, /) -> bytes:
        taken = bytes(self.buffer[: min(size, self.chunk)])
        del self.buffer[: len(taken)]
        return taken
