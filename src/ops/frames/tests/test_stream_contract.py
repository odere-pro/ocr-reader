from __future__ import annotations

import socket
from collections.abc import Callable, Iterator
from contextlib import contextmanager

import pytest

from ops.frames import ByteSink, ByteSource, Frame, FrameError, FramesConfig, codes, read_frame, write_frame
from ops.frames.fakes import FakeStream

pytestmark = pytest.mark.req("REQ-19")

CONFIG = FramesConfig()


@contextmanager
def _fake() -> Iterator[tuple[ByteSink, ByteSource, Callable[[], None]]]:
    stream = FakeStream(chunk=3)
    yield stream, stream, stream.close


@contextmanager
def _socket() -> Iterator[tuple[ByteSink, ByteSource, Callable[[], None]]]:
    left, right = socket.socketpair()
    sink, source = left.makefile("wb"), right.makefile("rb")

    def close() -> None:
        sink.close()
        left.shutdown(socket.SHUT_WR)

    try:
        yield sink, source, close
    finally:
        sink.close()
        source.close()
        left.close()
        right.close()


PIPES = {"fake": _fake, "socket": _socket}


@pytest.mark.parametrize("kind", sorted(PIPES))
def test_a_written_frame_is_read_back(kind: str) -> None:
    with PIPES[kind]() as (sink, source, close):
        write_frame(sink, Frame({"op": "parse", "id": "j1"}, b"date;amount\n"), CONFIG)
        write_frame(sink, Frame({"op": "ping"}), CONFIG)
        close()
        assert read_frame(source, CONFIG) == Frame({"op": "parse", "id": "j1"}, b"date;amount\n")
        assert read_frame(source, CONFIG) == Frame({"op": "ping"})
        assert read_frame(source, CONFIG) is None


@pytest.mark.parametrize("kind", sorted(PIPES))
def test_a_stream_that_ends_inside_a_frame_is_refused(kind: str) -> None:
    with PIPES[kind]() as (sink, source, close):
        sink.write(b"\x00\x00\x00\x10{")
        sink.flush()
        close()
        with pytest.raises(FrameError) as caught:
            read_frame(source, CONFIG)
        assert caught.value.code == codes.BAD_FRAME
