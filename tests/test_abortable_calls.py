"""A model call already sent stops when its job is cancelled or late: the connection closes and the gate is free."""

from __future__ import annotations

import json
import socket
import threading
import time
from collections.abc import Iterator
from contextlib import nullcontext

import httpx
import pytest

from adapters.models import OllamaProvider, local
from adapters.models.http import ProviderTimeout, new_http_client
from application import job_scope
from application.job_scope import JobScope
from application.ports import CancelToken, PageImage
from domain.errors import JobCancelled, JobTimeout

WAIT_S = 10.0
"""Seconds to wait. The value is generous: only a hang reaches it."""
READ_TIMEOUT_S = 60.0
PAGE = PageImage(number=1, image_png=b"x" * 300_000)
ANSWER = json.dumps({"message": {"content": "| a |"}, "done_reason": "stop"}).encode()


class Server:
    """A loopback server that reads a model call and answers after ``answer`` is set; ``hung_up`` is set by a client
    that closes the connection first."""

    def __init__(self) -> None:
        self.sock = socket.create_server(("127.0.0.1", 0))
        self.url = f"http://127.0.0.1:{self.sock.getsockname()[1]}"
        self.received, self.answer, self.hung_up = threading.Event(), threading.Event(), threading.Event()
        self.requests: list[bytes] = []
        self.chunks: list[bytes] = [b"HTTP/1.1 200 OK\r\nContent-Length: %d\r\n\r\n" % len(ANSWER) + ANSWER]
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self) -> None:
        while True:
            try:
                conn, _ = self.sock.accept()
            except OSError:
                return
            threading.Thread(target=self._talk, args=(conn,), daemon=True).start()

    def _talk(self, conn: socket.socket) -> None:
        """The server first answers the request that asks where the model runs. That request comes
        before each call.
        """
        with conn:
            data = b""
            while b"\r\n\r\n" not in data:
                data += conn.recv(65536)
            head, _, body = data.partition(b"\r\n\r\n")
            length = next(int(x.split(b":")[1]) for x in head.split(b"\r\n") if x.lower().startswith(b"content-length"))
            while len(body) < length:
                body += conn.recv(65536)
            if head.startswith(b"POST /api/show "):
                return conn.sendall(b"HTTP/1.1 200 OK\r\nConnection: close\r\nContent-Length: 2\r\n\r\n{}")
            self.requests.append(body)
            self.received.set()
            while not self.answer.wait(0.02):
                conn.settimeout(0.02)
                try:
                    if conn.recv(1) == b"":
                        return self.hung_up.set()
                except TimeoutError:
                    pass
                except OSError:
                    return self.hung_up.set()
            for chunk in self.chunks:
                conn.sendall(chunk)
                time.sleep(0.3)  # lint-tests: ok the fake server drips chunks to test a slow body


@pytest.fixture
def server() -> Iterator[Server]:
    out = Server()
    yield out
    out.answer.set()
    out.sock.close()


@pytest.fixture(autouse=True)
def one_call_gate(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(local, "_gate", local._ModelGate(1))


def provider(server: Server, timeout: float = READ_TIMEOUT_S, client: httpx.Client | None = None) -> OllamaProvider:
    return OllamaProvider(server.url, timeout=timeout, temperature=0, num_ctx=8192, max_tokens=4096, keep_alive="5m",
                          think=False, client=client)  # fmt: skip


def scope(token: CancelToken, late: threading.Event | None = None) -> JobScope:
    def check() -> None:
        if token.cancelled:
            raise JobCancelled("cancelled by caller")
        if late is not None and late.is_set():
            raise JobTimeout("late")

    return JobScope(check=check, remaining=lambda: None)


@pytest.mark.req("REQ-22")
@pytest.mark.parametrize("shared", [False, True], ids=["own_client", "shared_client"])
def test_a_cancel_closes_the_call_in_flight(server: Server, shared: bool):
    """The server sees the closed call and can stop the model."""
    token, client = CancelToken(), new_http_client(server.url) if shared else None
    threading.Thread(target=lambda: server.received.wait(WAIT_S) and token.cancel(), daemon=True).start()
    start = time.monotonic()
    with job_scope.activate(scope(token)), pytest.raises(JobCancelled):
        local.LocalVisionOCR(provider(server, client=client)).transcribe(PAGE, model="m")
    assert time.monotonic() - start < READ_TIMEOUT_S / 2
    assert server.hung_up.wait(WAIT_S)
    assert local._gate._active == 0


@pytest.mark.req("REQ-22")
def test_a_text_call_and_a_passed_deadline_stop_too(server: Server):
    with job_scope.activate(scope(CancelToken(), late=server.received)), pytest.raises(JobTimeout):
        local.LocalLanguageModel(provider(server)).complete_json(model="m", system="s", prompt="p", schema={})
    assert server.hung_up.wait(WAIT_S)


@pytest.mark.req("REQ-22")
def test_a_call_after_an_aborted_one_gets_its_own_answer(server: Server):
    token, client = CancelToken(), provider(server)
    threading.Thread(target=lambda: server.received.wait(WAIT_S) and token.cancel(), daemon=True).start()
    with job_scope.activate(scope(token)), pytest.raises(JobCancelled):
        client.vision(model="m", prompt="p", image_png=b"x")
    server.answer.set()
    assert client.vision(model="m", prompt="p", image_png=b"x").text == "| a |"


@pytest.mark.req("REQ-22")
def test_a_slow_answer_in_pieces_is_read_whole(server: Server):
    """The delay of 0.8 seconds is longer than one poll."""
    whole = server.chunks[0]
    server.chunks = [whole[:30], whole[30:60], whole[60:]]
    threading.Timer(0.8, server.answer.set).start()
    with job_scope.activate(scope(CancelToken())):
        result = local.LocalVisionOCR(provider(server)).transcribe(PAGE, model="m")
    assert result.markdown == "| a |\n"


@pytest.mark.req("REQ-27")
@pytest.mark.parametrize("in_job", [True, False])
def test_the_read_timeout_still_holds(server: Server, in_job: bool):
    start = time.monotonic()
    job = job_scope.activate(scope(CancelToken())) if in_job else nullcontext()
    with job, pytest.raises(ProviderTimeout):
        provider(server, timeout=0.7).vision(model="m", prompt="p", image_png=b"x")
    assert time.monotonic() - start >= 0.7


@pytest.mark.req("REQ-22")
def test_the_request_is_the_same_in_and_out_of_a_job(server: Server):
    server.answer.set()
    provider(server).vision(model="m", prompt="p", image_png=PAGE.image_png)
    with job_scope.activate(scope(CancelToken())):
        provider(server).vision(model="m", prompt="p", image_png=PAGE.image_png)
    assert len(server.requests) == 2
    assert server.requests[0] == server.requests[1]
