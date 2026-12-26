from __future__ import annotations

import contextlib
import json
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

from adapters.dashboard.actions import FORM
from adapters.dashboard.context import DashboardContext
from adapters.dashboard.dashboard import Dashboard
from adapters.dashboard.static_files import STATIC, StaticFile, static_files
from adapters.dashboard.views.run import UnknownRun

JSON = "application/json; charset=utf-8"
PAGES = ("/", "/progress", "/runs", "/logs", "/metrics", "/sql", "/config", "/inspector", "/inspector/open")
RUN_PAGE, RUN_API, STATIC_PATH = "/run/", "/api/run/", "/static/"
LOOPBACK_BINDS = ("127.0.0.1", "localhost", "::1")
MAX_BODY = 4096
MAX_LENGTH_DIGITS = 10
SECURITY_HEADERS = {
    "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; font-src 'self'; "
    "connect-src 'self'; img-src data:; form-action 'self'; frame-ancestors 'none'; base-uri 'none'",
    "X-Content-Type-Options": "nosniff",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Referrer-Policy": "same-origin",
    "Cache-Control": "no-store",
}
WILDCARD_BIND = "0.0.0.0"  # noqa: S104

ALLOWED_HOSTS = frozenset({"127.0.0.1", "localhost", "[::1]"})


@dataclass(frozen=True)
class Reply:
    status: int
    body: bytes = b""
    ctype: str = "text/plain; charset=utf-8"
    location: str = ""


def host_allowed(header: str | None) -> bool:
    if not header:
        return False
    name = header[: header.find("]") + 1] if header.startswith("[") else header.rsplit(":", 1)[0]
    return name.lower() in ALLOWED_HOSTS


def _routes(dash: Dashboard, query: dict[str, list[str]]) -> dict[str, Callable[[], bytes]]:
    given = {name: values[0] for name, values in query.items()}
    return {
        "/api/overview": dash.overview,
        "/api/progress": dash.progress,
        "/api/runs": lambda: dash.runs(query=given),
        "/api/logs": lambda: dash.logs(query=given),
        "/api/metrics": dash.metric_tables,
        "/api/config": dash.config,
        "/api/inspector": dash.inspector,
        "/api/sql": lambda: dash.sql(given.get("q")),
        "/progress.json": dash.progress_json,
        "/metrics.json": dash.metrics,
        "/health": dash.health,
    }


def _data(dash: Dashboard, path: str, query: str) -> Reply:
    build = _routes(dash, parse_qs(query)).get(path)
    if path.startswith(RUN_API):
        run_id = unquote(path.removeprefix(RUN_API))
        build = lambda: dash.run(run_id)  # noqa: E731
    if build is None:
        return Reply(404)
    try:
        return Reply(200, build(), JSON)
    except UnknownRun:
        return Reply(404, json.dumps({"status": "no such run"}).encode(), JSON)
    except sqlite3.Error:
        return Reply(503, json.dumps({"status": "database not readable"}).encode(), JSON)


def _get(dash: Dashboard, files: dict[str, StaticFile], target: str) -> Reply:
    url = urlparse(target)
    if url.path == "/swagger":
        return Reply(302, location=dash.context.api_docs)
    if url.path == "/inspector/open" and dash.inspector_is_on():
        return Reply(302, location=dash.context.inspector_url)
    if url.path in PAGES or url.path.startswith(RUN_PAGE):
        return _file(files, "index.html")
    if url.path.startswith(STATIC_PATH):
        return _file(files, url.path.removeprefix(STATIC_PATH))
    return _data(dash, url.path, url.query)


def _file(files: dict[str, StaticFile], name: str) -> Reply:
    found = files.get(name)
    return Reply(404) if found is None else Reply(200, found.body, found.ctype)


def _post(dash: Dashboard, handler: BaseHTTPRequestHandler) -> Reply:
    path, headers = urlparse(handler.path).path, handler.headers
    if not dash.actions.has(path):
        return Reply(404)
    if headers.get("Content-Type", "").split(";")[0].strip().lower() != FORM:
        return Reply(415)
    length = headers.get("Content-Length", "")
    if not (length.isascii() and length.isdigit()):
        return Reply(400)
    if len(length) > MAX_LENGTH_DIGITS or int(length) > MAX_BODY:
        return Reply(413)
    body = handler.rfile.read(int(length))
    if not dash.actions.allowed(headers, body):  # type: ignore
        return Reply(403)
    return Reply(303, location=dash.actions.run(path, body))


def make_handler(dash: Dashboard, files: dict[str, StaticFile]) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        server_version, sys_version = "ocr-reader", ""
        timeout = 15

        def do_GET(self) -> None:
            self._reply(lambda: _get(dash, files, self.path))

        def do_POST(self) -> None:
            self._reply(lambda: _post(dash, self))

        def _reply(self, build: Callable[[], Reply]) -> None:
            reply = build() if host_allowed(self.headers.get("Host")) else Reply(421)
            if reply.status >= 400 and not reply.body:
                self.send_error(reply.status)
                return
            self.send_response(reply.status)
            self.send_header("Content-Type", reply.ctype)
            if reply.location:
                self.send_header("Location", reply.location)
            for name, value in SECURITY_HEADERS.items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(reply.body)

        def log_message(self, format: str, *args: Any) -> None:
            pass

    return Handler


def serve(
    db: Path,
    host: str = "127.0.0.1",
    port: int = 8771,
    *,
    allow_wildcard: bool = False,
    context: DashboardContext | None = None,
    connect: Callable[[], sqlite3.Connection] | None = None,
    cancel: Callable[[str], bool] | None = None,
    static: Path = STATIC,
) -> ThreadingHTTPServer:
    if host not in LOOPBACK_BINDS and not (allow_wildcard and host == WILDCARD_BIND):
        raise ValueError("the dashboard only binds to loopback")
    if connect is None and not db.exists():
        from adapters.telemetry.sqlite import SqliteRunStore

        with contextlib.suppress(OSError, sqlite3.Error):
            SqliteRunStore(db).close()
    dash = Dashboard(db, context, connect=connect, cancel=cancel)
    return ThreadingHTTPServer((host, port), make_handler(dash, static_files(static)))
