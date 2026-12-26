from __future__ import annotations

import hashlib
import http.client
import json
import threading
from collections.abc import Iterator
from pathlib import Path

import pytest

from adapters.dashboard import serve
from adapters.dashboard.static_files import STATIC

from .static_build import FILES, INDEX, built

UI = Path(__file__).resolve().parents[4] / "dashboard-ui"
CONFIG = ("index.html", "manifest.mjs", "package.json", "package-lock.json", "tsconfig.json", "vite.config.ts")
TYPES = {
    "index.html": "text/html; charset=utf-8",
    "app.js": "text/javascript; charset=utf-8",
    "app.css": "text/css; charset=utf-8",
    "mono.woff2": "font/woff2",
    "LICENSE.txt": "text/plain; charset=utf-8",
}


@pytest.fixture
def port(tmp_path: Path) -> Iterator[int]:
    server = serve(tmp_path / "x.db", port=0, static=built(tmp_path))
    threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()
    yield server.server_address[1]
    server.shutdown()
    server.server_close()


def get(port: int, path: str) -> tuple[int, str, bytes]:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    conn.request("GET", path)
    reply = conn.getresponse()
    body = reply.read()
    conn.close()
    return reply.status, reply.headers["Content-Type"], body


def source_hash(folder: Path) -> str:
    code = [
        p for p in (folder / "src").rglob("*") if p.is_file() and p.name[0] != "." and not p.name.endswith(".test.ts")
    ]
    paths = [p.relative_to(folder).as_posix() for p in (*code, *(folder / name for name in CONFIG))]
    found = hashlib.sha256()
    for path in sorted(paths):
        found.update(path.encode() + b"\0" + (folder / path).read_bytes() + b"\0")
    return found.hexdigest()


@pytest.mark.req("REQ-26")
def test_the_committed_dashboard_build_is_fresh():
    manifest = json.loads((STATIC / "manifest.json").read_text(encoding="utf-8"))
    hashes = {name: hashlib.sha256((STATIC / name).read_bytes()).hexdigest() for name in manifest["files"]}
    assert manifest["sources"] == source_hash(UI), "the UI sources changed: run make dev ui"
    assert manifest["files"] == hashes, "a built file changed: run make dev ui"
    assert "index.html" in hashes


@pytest.mark.req("REQ-26")
@pytest.mark.parametrize(
    "path",
    [
        *("/", "/progress", "/runs?status=ok", "/run/r1", "/run/%2E%2E%2Fx", "/logs", "/metrics"),
        *("/sql?q=x", "/config", "/inspector"),
    ],
)
def test_each_page_address_gives_the_app(port: int, path: str):
    assert get(port, path) == (200, TYPES["index.html"], INDEX.encode())


@pytest.mark.req("REQ-26")
@pytest.mark.parametrize("name", sorted(FILES))
def test_each_built_file_has_its_type(port: int, name: str):
    assert get(port, f"/static/{name}") == (200, TYPES[name], FILES[name])


@pytest.mark.req("REQ-26")
@pytest.mark.parametrize(
    "path",
    [
        *("/static/", "/static", "/static/unlisted.js", "/static/manifest.json", "/static/../outside.txt"),
        *("/static/%2e%2e/outside.txt", "/static/..%2Foutside.txt", "/static//app.js", "/static/./app.js"),
        *("/static/app%2Ejs", "/static/APP.JS", "/app.js", "/nothing", "/api", "/api/nothing", "/api/"),
    ],
)
def test_a_name_that_is_not_in_the_build_is_not_found(port: int, path: str):
    status, _, body = get(port, path)
    assert status == 404
    assert b"secret" not in body


@pytest.mark.req("REQ-26")
def test_without_a_build_the_data_is_still_served(tmp_path: Path):
    server = serve(tmp_path / "x.db", port=0, static=tmp_path / "none")
    threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()
    try:
        port = server.server_address[1]
        assert (get(port, "/")[0], get(port, "/api/overview")[0]) == (404, 200)
    finally:
        server.shutdown()
        server.server_close()
