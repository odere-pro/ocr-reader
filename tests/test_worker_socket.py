"""The worker on a Unix socket: one connection, the same frames, then the end of the process."""

from __future__ import annotations

import json
import os
import socket
import struct
import subprocess
import sys
import tempfile
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from adapters.worker.serve import EXIT_CONFIGURATION
from tests.waiting import wait_until

ROOT = Path(__file__).resolve().parents[1]
CSV = b"Date;Description;Amount;Balance\n2026-01-02;ONE;-1,00;9,00\n2026-01-03;TWO;-1,00;8,00\n"
WAIT_S = 60.0


@pytest.fixture
def path() -> Iterator[Path]:
    """A socket path has about 100 characters at most, so the folder sits in /tmp."""
    with tempfile.TemporaryDirectory(dir="/tmp") as folder:
        yield Path(folder) / "r.sock"


def start(*args: str) -> subprocess.Popen[bytes]:
    return subprocess.Popen(  # noqa: S603  (our own interpreter)
        [sys.executable, "-m", "adapters.worker", *args],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        cwd=ROOT,
        env={**os.environ, "PYTHONPATH": str(ROOT / "src")},
    )


def _try_connect(path: Path) -> socket.socket | None:
    client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        client.connect(str(path))
    except OSError:
        client.close()
        return None
    return client


def connect(path: Path) -> socket.socket:
    found: list[socket.socket] = []

    def connected() -> bool:
        client = _try_connect(path)
        if client is not None:
            found.append(client)
        return client is not None

    assert wait_until(connected, WAIT_S), path
    return found[0]


def ask(client: socket.socket, data: bytes = b"", **header: Any) -> dict[str, Any]:
    raw = json.dumps({"protocol": 1, "id": "j1", "op": "parse", "size": len(data)} | header).encode()
    client.sendall(struct.pack(">I", len(raw)) + raw + data)
    with client.makefile("rb") as stream:
        return json.loads(stream.read(struct.unpack(">I", stream.read(4))[0]))


@pytest.mark.req("REQ-19")
def test_one_connection_is_served_and_then_the_process_ends(path: Path):
    """A second host is refused at once."""
    worker = start("--listen", str(path))

    with connect(path) as client:
        assert ask(client, op="hello")["ok"]
        assert not path.exists()
        assert len(ask(client, CSV, filename="a.csv")["report"]["transactions"]) == 2
        assert ask(client, CSV, filename="b.csv")["ok"]
    out, err = worker.communicate(timeout=WAIT_S)

    assert (worker.returncode, out) == (0, b"")
    assert err == b"ocr-reader worker: ready\n"


@pytest.mark.req("REQ-19")
def test_only_the_owner_and_the_group_may_connect_and_an_old_socket_is_replaced(path: Path):
    with socket.socket(socket.AF_UNIX) as old:
        old.bind(str(path))
    worker = start("--listen", str(path))
    first = path.stat().st_ino
    assert wait_until(lambda: path.exists() and path.stat().st_ino != first, WAIT_S)

    mode = path.stat().st_mode & 0o777
    connect(path).close()
    worker.communicate(timeout=WAIT_S)

    assert mode == 0o660


@pytest.mark.req("REQ-19")
@pytest.mark.parametrize("args", [("--listen",), ("--listen", "relative.sock"), ("--other", "/x"), ("x",)])
def test_other_arguments_are_a_configuration_error(args: tuple[str, ...]):
    worker = start(*args)
    _, err = worker.communicate(timeout=WAIT_S)

    assert worker.returncode == EXIT_CONFIGURATION
    assert err == b"ocr-reader worker: stopped: ConfigurationError\n"


@pytest.mark.req("REQ-19")
def test_a_file_in_the_way_is_not_removed(path: Path):
    path.write_text("kept")
    worker = start("--listen", str(path))
    worker.communicate(timeout=WAIT_S)

    assert worker.returncode == EXIT_CONFIGURATION
    assert path.read_text() == "kept"


@pytest.mark.req("REQ-19")
def test_the_socket_worker_honours_the_csv_reply(path: Path):
    worker = start("--listen", str(path))

    with connect(path) as client:
        reply = ask(client, CSV, filename="a.csv", options={"reply": "csv"})
    worker.communicate(timeout=WAIT_S)

    assert "report" not in reply
    assert "bank_key" in reply["csv"].splitlines()[0]
    assert {"metadata", "source_columns", "pending_rows"} <= reply.keys()
