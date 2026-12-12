#!/usr/bin/env python3
"""Start the worker like run-worker.sh and send the metadata of each run to the dashboard's server.

For a host app that opens no socket itself. Bytes go through unchanged. A server that is down or refuses a run never
delays or fails a file. Standard library only: the host app runs it with the system Python.
"""

import json
import os
import queue
import struct
import subprocess
import sys
import threading
import urllib.request
from collections.abc import Iterator
from pathlib import Path
from typing import BinaryIO, cast

WORKER = Path(__file__).resolve().with_name("run-worker.sh")
PORT = os.environ.get("OCR_READER_API_PORT", "8000")
CHUNK = 64 * 1024
MAX_ANSWER_BYTES = 256 * 1024 * 1024
SEND_S = 2.0
STOP_S = 5.0
"""Seconds to wait for a worker that receives the end signal."""
WAIT_S = 3.0
"""Seconds to wait at the end for the runs not sent yet."""


def send(runs: "queue.Queue[bytes | None]") -> None:
    """It ignores the proxy settings of the environment, because the address is this computer's own. A
    run that fails to send is only not shown.
    """
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    while (body := runs.get()) is not None:
        request = urllib.request.Request(
            f"http://127.0.0.1:{int(PORT)}/v1/runs", data=body, headers={"Content-Type": "application/json"}
        )
        try:
            opener.open(request, timeout=SEND_S).close()
        except (OSError, ValueError):
            continue


def copy_in(sink: BinaryIO) -> None:
    """When the worker ended, its exit code says why."""
    try:
        while chunk := os.read(0, CHUNK):
            sink.write(chunk)
            sink.flush()
        sink.close()
    except OSError:
        return


def frames(stream: BinaryIO) -> Iterator[bytes]:
    """Each frame of the worker, prefix and body. ValueError for one that is cut or too large."""
    while prefix := stream.read(4):
        if len(prefix) < 4:
            raise ValueError("cut frame")
        size = struct.unpack(">I", prefix)[0]
        if size > MAX_ANSWER_BYTES:
            raise ValueError("frame too large")
        body = stream.read(size)
        if len(body) < size:
            raise ValueError("cut frame")
        yield prefix + body


def end(worker: "subprocess.Popen[bytes]") -> int:
    """Stop a worker whose frames cannot be followed any more; never an exit code of 0."""
    worker.terminate()
    try:
        return worker.wait(STOP_S) or 1
    except subprocess.TimeoutExpired:
        worker.kill()
        return worker.wait() or 1


def metadata(body: bytes) -> bytes:
    """The run record of one reply as JSON; empty when it has none."""
    try:
        found = json.loads(body).get("metadata")
    except (ValueError, AttributeError, RecursionError):
        return b""
    return json.dumps(found).encode() if found else b""


def main() -> int:
    worker = subprocess.Popen(  # noqa: S603  (the script beside this one, no shell)
        [str(WORKER), *sys.argv[1:]], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL
    )
    source, sink = cast(BinaryIO, worker.stdout), cast(BinaryIO, worker.stdin)
    runs: queue.Queue[bytes | None] = queue.Queue(maxsize=100)
    sender = threading.Thread(target=send, args=(runs,), daemon=True)
    sender.start()
    threading.Thread(target=copy_in, args=(sink,), daemon=True).start()
    broken = 0
    try:
        for frame in frames(source):
            sys.stdout.buffer.write(frame)
            sys.stdout.buffer.flush()
            if (run := metadata(frame[4:])) and not runs.full():
                runs.put(run)
    except ValueError:
        broken = end(worker)
    runs.put(None)
    sender.join(WAIT_S)
    return broken or worker.wait()


if __name__ == "__main__":
    raise SystemExit(main())
