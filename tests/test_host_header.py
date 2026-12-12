"""Host header guard: API and dashboard accept loopback names only (DNS rebinding)."""

from __future__ import annotations

import http.client
import threading
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from adapters.api.app import create_app
from adapters.dashboard.server import host_allowed, serve


class _Svc:
    pass


@pytest.mark.req("REQ-17")
@pytest.mark.parametrize("host", ["localhost", "localhost:8000", "127.0.0.1:80", "[::1]", "[::1]:8000"])
def test_api_accepts_loopback_host(host: str) -> None:
    with TestClient(create_app(service_factory=lambda: _Svc()), base_url=f"http://{host}") as c:  # type: ignore[arg-type,return-value]
        assert c.get("/openapi.json").status_code == 200


@pytest.mark.req("REQ-17")
@pytest.mark.parametrize("host", ["evil.example", "evil.example:8000", "localhost.evil.example", "testserver"])
def test_api_rejects_other_host(host: str) -> None:
    with TestClient(create_app(service_factory=lambda: _Svc()), base_url=f"http://{host}") as c:  # type: ignore[arg-type,return-value]
        assert c.get("/openapi.json").status_code == 421


@pytest.mark.req("REQ-17")
def test_host_allowed_rules() -> None:
    assert all(host_allowed(h) for h in ("localhost", "127.0.0.1:8765", "[::1]:8765", "LOCALHOST"))
    assert not any(host_allowed(h) for h in (None, "", "evil.example", "127.0.0.1.evil.example:80"))


@pytest.mark.req("REQ-26")
def test_dashboard_rejects_bad_host_and_accepts_localhost(tmp_path: Path) -> None:
    server = serve(tmp_path / "runs.db", port=0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    port = server.server_address[1]
    try:
        for host, status in (("evil.example", 421), (f"localhost:{port}", 200)):
            conn = http.client.HTTPConnection("127.0.0.1", port)
            conn.request("GET", "/sql?q=select+1", headers={"Host": host})
            assert conn.getresponse().status == status
            conn.close()
    finally:
        server.shutdown()
        server.server_close()
