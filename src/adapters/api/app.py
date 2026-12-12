"""FastAPI app factory. The lifespan owns the one service: built on startup, closed on shutdown.

The server runs at most four service calls at once (parse, inspect, validate, rows). Health checks are exempt.
The upload limit adds 16 KiB for form fields and boundaries. The server serves /docs itself
(``adapters.api.swagger``), because the framework pages load scripts from another host.
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import Any

import anyio.to_thread
from fastapi import FastAPI
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from adapters.api import swagger
from adapters.api.errors import install_handlers, problem_response
from adapters.api.routes import Service, router
from adapters.api.upload import too_large

DEFAULT_MAX_UPLOAD = 50 * 1024 * 1024
DEFAULT_MAX_JOBS = 4
MULTIPART_SLACK = 16 * 1024


class _BodyCounter:
    """Counts received body bytes; once past ``limit`` it reports a disconnect and swallows the app's output."""

    def __init__(self, limit: int, receive: Receive, send: Send) -> None:
        self.limit, self._receive, self._send = limit, receive, send
        self.seen = 0
        self.over = False

    async def receive(self) -> Message:
        if self.over:
            return {"type": "http.disconnect"}
        message = await self._receive()
        if message["type"] == "http.request":
            self.seen += len(message.get("body", b""))
            if self.seen > self.limit:
                self.over = True
                return {"type": "http.disconnect"}
        return message

    async def send(self, message: Message) -> None:
        if not self.over:
            await self._send(message)


class BodyLimitMiddleware:
    """Pure ASGI: counts the body bytes of every POST as they arrive and answers 413 once past ``limit``.

    The check is on received bytes, not on Content-Length, so a chunked body is cut off early too."""

    def __init__(self, app: ASGIApp, *, limit: int, detail: str) -> None:
        self.app = app
        self.limit = limit
        self.detail = detail

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] != "POST":
            await self.app(scope, receive, send)
            return
        if self._declared_too_large(scope):
            await self._refuse(scope, receive, send)
            return
        guard = _BodyCounter(self.limit, receive, send)
        try:
            await self.app(scope, guard.receive, guard.send)
        except Exception:
            if not guard.over:
                raise
        if guard.over:
            await self._refuse(scope, receive, send)

    def _declared_too_large(self, scope: Scope) -> bool:
        declared = dict(scope["headers"]).get(b"content-length", b"")
        return declared.isdigit() and int(declared) > self.limit

    async def _refuse(self, scope: Scope, receive: Receive, send: Send) -> None:
        await problem_response("file_too_large", self.detail)(scope, receive, send)


LOOPBACK_HOSTS = ("127.0.0.1", "localhost", "[::1]")


def host_name(header: str) -> str:
    """Host header without its port (``[::1]:80`` -> ``[::1]``)."""
    if header.startswith("["):
        return header[: header.find("]") + 1].lower()
    return header.rsplit(":", 1)[0].lower()


class HostGuardMiddleware:
    """Reject requests whose Host header is not allowed (DNS rebinding): 421."""

    def __init__(self, app: ASGIApp, hosts: tuple[str, ...]) -> None:
        self.app = app
        self.hosts = frozenset(hosts)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] in ("http", "websocket"):
            host = dict(scope["headers"]).get(b"host", b"").decode("latin-1")
            if host_name(host) not in self.hosts:
                if scope["type"] == "http":
                    await JSONResponse({"error": "host not allowed"}, status_code=421)(scope, receive, send)
                return
        await self.app(scope, receive, send)


def create_app(
    service_factory: Callable[[], Service] | None = None,
    *,
    config: Any = None,
    max_upload_bytes: int | None = None,
    max_concurrent_jobs: int | None = None,
    allowed_hosts: tuple[str, ...] = LOOPBACK_HOSTS,
) -> FastAPI:
    """``service_factory`` builds the service at startup (default: ``build_service(config)``).

    ``max_upload_bytes`` defaults to the config's ``max_bytes``; bigger uploads get 413 ``file_too_large``.

    ``max_concurrent_jobs`` (default: the config's, else 4) sizes the one thread limiter all service calls share.

    ``allowed_hosts`` limits the Host header (DNS-rebinding guard); others get 421."""
    limit = max_upload_bytes or getattr(config, "max_bytes", None) or DEFAULT_MAX_UPLOAD

    jobs = max_concurrent_jobs or getattr(config, "max_concurrent_jobs", None) or DEFAULT_MAX_JOBS

    def build() -> Service:
        if service_factory is not None:
            return service_factory()
        from wiring import build_service

        return build_service(config)  # type: ignore[return-value]

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.limiter = anyio.CapacityLimiter(jobs)
        service = await anyio.to_thread.run_sync(build)
        app.state.service = service
        try:
            yield
        finally:
            closer = getattr(service, "close", None)
            if closer is not None:
                await anyio.to_thread.run_sync(closer)

    app = FastAPI(title="ocr-reader", version="1", lifespan=lifespan, docs_url=None, redoc_url=None)
    app.state.max_upload_bytes = limit
    install_handlers(app)
    app.include_router(router)
    app.include_router(swagger.router)

    app.add_middleware(BodyLimitMiddleware, limit=limit + MULTIPART_SLACK, detail=str(too_large(limit)))

    app.add_middleware(HostGuardMiddleware, hosts=allowed_hosts)

    return app


def app_from_env() -> FastAPI:
    """Uvicorn factory: ``uvicorn --factory adapters.api.app:app_from_env``.

    ``OCR_READER_CONFIG`` = path of a TOML config (default settings if unset). The process is the server's own, so the
    offline guard is on unless the config sets ``offline_guard``."""
    from wiring import ReaderConfig

    path = os.environ.get("OCR_READER_CONFIG")
    cfg = ReaderConfig.from_toml(path) if path else ReaderConfig()
    if "offline_guard" not in cfg.model_fields_set:
        cfg = cfg.model_copy(update={"offline_guard": True})
    return create_app(config=cfg)
