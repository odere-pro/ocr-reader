"""docker/run-worker-logged.py: the worker's bytes unchanged, its metadata to the local server, never a failed file."""

from __future__ import annotations

import http.server
import json
import os
import struct
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

DOCKER = Path(__file__).resolve().parents[1] / "docker"
CANARY = "KANARIEFAGEL"
REPLY = {"id": "a", "ok": True, "report": {"x": CANARY}, "metadata": {"run_id": "r1", "interface": "worker"}}


def _frame(body: dict) -> bytes:
    raw = json.dumps(body).encode()
    return struct.pack(">I", len(raw)) + raw


@pytest.fixture
def script(tmp_path: Path) -> Path:
    """A copy of the script beside a stand-in worker that echoes its arguments' count and one reply per frame."""
    copy = tmp_path / "run-worker-logged.py"
    copy.write_bytes((DOCKER / copy.name).read_bytes())
    worker = tmp_path / "run-worker.sh"
    reply = tmp_path / "reply"
    reply.write_bytes(_frame(REPLY))
    worker.write_text(f"#!/bin/sh\nhead -c 4 >/dev/null\ncat '{reply}' '{reply}'\nexit 7\n")
    worker.chmod(0o700)
    return copy


@pytest.fixture
def posted() -> Iterator[tuple[int, list[bytes]]]:
    bodies: list[bytes] = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            bodies.append(self.rfile.read(int(self.headers["Content-Length"])))
            self.send_response(500 if len(bodies) == 1 else 201)
            self.end_headers()

        def log_message(self, format: str, *args: object) -> None: ...

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server.server_port, bodies
    server.shutdown()


def _run(script: Path, port: int) -> subprocess.CompletedProcess[bytes]:
    env = {**os.environ, "OCR_READER_API_PORT": str(port), "http_proxy": "http://127.0.0.1:1"}
    args = [sys.executable, str(script)]
    return subprocess.run(args, input=b"\0\0\0\0", capture_output=True, env=env, timeout=30)  # noqa: S603


@pytest.mark.req("REQ-24")
def test_bytes_and_exit_code_go_through_and_only_the_metadata_is_sent(script: Path, posted) -> None:
    """A refused run stops nothing."""
    port, bodies = posted
    done = _run(script, port)

    assert (done.stdout, done.returncode) == (_frame(REPLY) * 2, 7)
    assert [json.loads(b) for b in bodies] == [REPLY["metadata"]] * 2
    assert CANARY.encode() not in b"".join(bodies)
    assert done.stderr == b""


def _worker(script: Path, output: bytes, end: str = "exit 0") -> None:
    reply, worker = script.with_name("reply"), script.with_name("run-worker.sh")
    reply.write_bytes(output)
    worker.write_text(f"#!/bin/sh\ncat '{reply}'\n{end}\n")


@pytest.mark.req("REQ-19")
def test_an_empty_frame_goes_through_and_the_next_one_too(script: Path, posted) -> None:
    port, bodies = posted
    _worker(script, b"\0\0\0\0" + _frame(REPLY))
    done = _run(script, port)

    assert (done.stdout, done.returncode) == (b"\0\0\0\0" + _frame(REPLY), 0)
    assert len(bodies) == 1


@pytest.mark.req("REQ-19")
@pytest.mark.parametrize(
    ("tail", "end"),
    [
        (struct.pack(">I", 0xFFFFFFFF), "exec sleep 20"),
        (struct.pack(">I", 9) + b"cut", "exit 0"),
        (b"\0\0", "exit 0"),
    ],
    ids=["oversized", "cut-body", "cut-prefix"],
)
def test_a_broken_frame_ends_the_worker(script: Path, tail: bytes, end: str) -> None:
    _worker(script, _frame(REPLY) + tail, end)
    begin = time.monotonic()
    done = _run(script, 1)

    assert done.stdout == _frame(REPLY)
    assert done.returncode != 0
    assert time.monotonic() - begin < 15


@pytest.mark.req("REQ-19")
def test_a_server_that_is_down_fails_no_file(script: Path) -> None:
    done = _run(script, 1)

    assert (done.stdout, done.returncode) == (_frame(REPLY) * 2, 7)


@pytest.mark.req("REQ-19")
def test_the_worker_never_pulls_an_image() -> None:
    assert "docker run --pull never " in (DOCKER / "run-worker.sh").read_text()
