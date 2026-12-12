"""Local dashboard over the SQLite run store: KPIs, trend, runs, errors, logs, per-run details, read-only SQL.

Standard library only, server-rendered HTML, bound to 127.0.0.1, read-only database connection for every page.
A POST does one of the actions in ``actions.py``, for a page of this server only. One of them writes: a cancel.

    uv run ocr-reader dash --db out/ocr-reader.db

The header ``Referrer-Policy: no-referrer`` would make a form send ``Origin: null``, so the server uses
``same-origin``. The redirect target is a fixed address, never one of the request. ``Message`` has ``get()``,
which the action check uses. A client that sends nothing must not hold a thread, so the handler times out
after 15 seconds. The handler keeps the terminal quiet. With no volume, every page says so. The server creates
the schema so the page renders empty.
"""

from __future__ import annotations

import contextlib
import json
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from adapters.dashboard.actions import FORM
from adapters.dashboard.context import DashboardContext
from adapters.dashboard.markup import esc, page
from adapters.dashboard.pages import Dashboard as Dashboard
from adapters.telemetry.queries import MAX_ROWS as MAX_ROWS

HTML, JSON = "text/html", "application/json"
LOOPBACK_BINDS = ("127.0.0.1", "localhost", "::1")
MAX_BODY = 4096
MAX_LENGTH_DIGITS = 10
SECURITY_HEADERS = {
    "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; img-src data:; form-action 'self'; "
    "frame-ancestors 'none'; base-uri 'none'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "same-origin",
    "Cache-Control": "no-store",
}
WILDCARD_BIND = "0.0.0.0"  # noqa: S104  (only with ``allow_wildcard``: a container's published port)

ALLOWED_HOSTS = frozenset({"127.0.0.1", "localhost", "[::1]"})


@dataclass(frozen=True)
class Reply:
    status: int
    body: bytes = b""
    ctype: str = HTML
    location: str = ""


def host_allowed(header: str | None) -> bool:
    """True when the Host header names loopback (any port): the DNS-rebinding guard."""
    if not header:
        return False
    name = header[: header.find("]") + 1] if header.startswith("[") else header.rsplit(":", 1)[0]
    return name.lower() in ALLOWED_HOSTS


def _first(query: dict[str, list[str]], name: str) -> str | None:
    return (query.get(name) or [None])[0]


def _routes(dash: Dashboard, query: dict[str, list[str]]) -> dict[str, tuple[Callable[[], bytes], str]]:
    given = {name: values[0] for name, values in query.items()}
    return {
        "/": (dash.overview, HTML),
        "/runs": (lambda: dash.runs(query=given), HTML),
        "/logs": (lambda: dash.logs(query=given), HTML),
        "/progress": (dash.progress, HTML),
        "/progress.json": (dash.progress_json, JSON),
        "/config": (dash.config, HTML),
        "/inspector": (dash.inspector, HTML),
        "/inspector/open": (dash.inspector, HTML),
        "/sql": (lambda: dash.sql(_first(query, "q")), HTML),
        "/metrics.json": (dash.metrics, JSON),
        "/health": (dash.health, JSON),
    }


def _answer(dash: Dashboard, target: str) -> tuple[int, bytes, str] | None:
    """(status, body, type) of a path; None when there is no such page. A database that cannot be read is a 503."""
    url = urlparse(target)
    found = _routes(dash, parse_qs(url.query)).get(url.path)
    if found is None and url.path.startswith("/run/"):
        found = (lambda: dash.run(url.path[5:])), HTML
    if found is None:
        return None
    build, ctype = found
    try:
        return 200, build(), ctype
    except sqlite3.Error as exc:
        if ctype == JSON:
            return 503, json.dumps({"status": "database not readable"}).encode(), JSON
        text = f'<p class="err">The run database cannot be read ({esc(type(exc).__name__)}).</p><p>Run a job first.</p>'
        return 503, page("Error", text), HTML


def _get(dash: Dashboard, target: str) -> Reply | None:
    if urlparse(target).path == "/swagger":
        return Reply(302, location=dash.context.api_docs)
    if urlparse(target).path == "/inspector/open" and dash.inspector_is_on():
        return Reply(302, location=dash.context.inspector_url)
    found = _answer(dash, target)
    return None if found is None else Reply(*found)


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


def make_handler(dash: Dashboard) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        server_version, sys_version = "ocr-reader", ""
        timeout = 15

        def do_GET(self) -> None:
            self._reply(lambda: _get(dash, self.path) or Reply(404))

        def do_POST(self) -> None:
            self._reply(lambda: _post(dash, self))

        def _reply(self, build: Callable[[], Reply]) -> None:
            reply = build() if host_allowed(self.headers.get("Host")) else Reply(421)
            if reply.status >= 400 and not reply.body:
                self.send_error(reply.status)
                return
            self.send_response(reply.status)
            self.send_header("Content-Type", f"{reply.ctype}; charset=utf-8")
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
) -> ThreadingHTTPServer:
    if host not in LOOPBACK_BINDS and not (allow_wildcard and host == WILDCARD_BIND):
        raise ValueError("the dashboard only binds to loopback")
    if not db.exists():
        from adapters.telemetry.sqlite import SqliteRunStore

        with contextlib.suppress(OSError, sqlite3.Error):
            SqliteRunStore(db).close()
    return ThreadingHTTPServer((host, port), make_handler(Dashboard(db, context)))
