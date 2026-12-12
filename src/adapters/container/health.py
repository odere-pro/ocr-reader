"""One probe per service, asked over loopback inside its own container. Standard library only: it runs every 30 s.

The edge checks its own ports only. A server that is down is the health of that server.
"""

from __future__ import annotations

import http.client
import json
import os
import socket
import time
from pathlib import Path

PORTS = {"api": 8000, "mcp": 8090, "dash": 8770}
INSPECTOR_PORT = 6274
TIMEOUT_S = 2.5
ALIVE_MAX_AGE_S = 30.0
_INITIALIZE = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {"protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "health", "version": "1"}},
}


def _ask(port: int, method: str, path: str, body: str | None = None, session: str = "") -> tuple[int, str]:
    """(status, MCP session id) of one request."""
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=TIMEOUT_S)
    headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
    try:
        conn.request(method, path, body=body, headers=headers | ({"Mcp-Session-Id": session} if session else {}))
        reply = conn.getresponse()
        return reply.status, reply.headers.get("Mcp-Session-Id", "")
    finally:
        conn.close()


def _mcp(port: int) -> bool:
    """A handshake, and the end of its session: one is opened every 30 s for as long as the server runs."""
    status, session = _ask(port, "POST", "/mcp", json.dumps(_INITIALIZE))
    return status == 200 and _ask(port, "DELETE", "/mcp", session=session)[0] == 200


def _listens(port: int) -> bool:
    with socket.create_connection(("127.0.0.1", port), timeout=TIMEOUT_S):
        return True


def _worker() -> bool:
    alive = Path(os.environ["OCR_READER_ALIVE_FILE"])
    return time.time() - alive.stat().st_mtime < ALIVE_MAX_AGE_S


def healthy(service: str) -> bool:
    """False for any failure, a refused connection included."""
    try:
        if service == "worker":
            return _worker()
        if service == "edge":
            return all(_listens(port) for port in (*PORTS.values(), INSPECTOR_PORT))
        port = PORTS[service]
        if service == "mcp":
            return _mcp(port)
        return _ask(port, "GET", "/health/ready" if service == "api" else "/health")[0] == 200
    except (OSError, KeyError, http.client.HTTPException):
        return False
