"""Socket reads that look at the running job's cancel and deadline while the model server is still working.

A read waits in short slices up to its own timeout. An exception from ``job_scope.check`` leaves through httpcore, which
closes the connection, so the server sees the client go and can stop. What is sent does not change.

A socket timeout of 0 would mean non-blocking, so ``MIN_SLICE_S`` is the smallest slice.
"""

from __future__ import annotations

import ssl
import time
from collections.abc import Iterable
from typing import Any

import httpcore
import httpx

from application import job_scope

POLL_S = 0.25
MIN_SLICE_S = 0.001


class _PolledStream(httpcore.NetworkStream):
    def __init__(self, inner: httpcore.NetworkStream) -> None:
        self._inner = inner

    def read(self, max_bytes: int, timeout: float | None = None) -> bytes:
        end = None if timeout is None else time.monotonic() + timeout
        while True:
            job_scope.check()
            left = POLL_S if end is None else end - time.monotonic()
            try:
                return self._inner.read(max_bytes, max(MIN_SLICE_S, min(POLL_S, left)))
            except httpcore.ReadTimeout:
                if end is not None and time.monotonic() >= end:
                    raise

    def write(self, buffer: bytes, timeout: float | None = None) -> None:
        self._inner.write(buffer, timeout)

    def close(self) -> None:
        self._inner.close()

    def start_tls(
        self, ssl_context: ssl.SSLContext, server_hostname: str | None = None, timeout: float | None = None
    ) -> httpcore.NetworkStream:
        return _PolledStream(self._inner.start_tls(ssl_context, server_hostname, timeout))

    def get_extra_info(self, info: str) -> Any:
        return self._inner.get_extra_info(info)


class _PolledBackend(httpcore.SyncBackend):
    def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options: Iterable[Any] | None = None,
    ) -> httpcore.NetworkStream:
        return _PolledStream(super().connect_tcp(host, port, timeout, local_address, socket_options))


def abortable_transport() -> httpx.HTTPTransport:
    """httpx's own transport with polled reads. It has no public option for the backend of its pool."""
    transport = httpx.HTTPTransport(trust_env=False)
    pool: Any = transport._pool
    pool._network_backend = _PolledBackend()
    return transport
