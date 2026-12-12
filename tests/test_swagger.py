"""Swagger UI comes from the package: no other host, and exactly the files that were reviewed."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from adapters.api import swagger
from adapters.api.app import create_app

FOLDER = Path(swagger.__file__).parent
SHA256 = {
    "swagger-ui-bundle.js": "e6a898692f2d768e807c3ba4626068a69a2c5dd960dd6c76f3e4d3a3de180af2",
    "swagger-ui.css": "5ed08757e53da3e026d6cbecc61fe5d43585c9560b302d534ad56692519a273d",
}


@pytest.fixture
def client():
    with TestClient(create_app(service_factory=lambda: object()), base_url="http://localhost") as c:  # type: ignore[arg-type,return-value]
        yield c


@pytest.mark.req("REQ-17")
@pytest.mark.parametrize("name", SHA256)
def test_the_shipped_files_are_the_pinned_ones(name: str):
    assert hashlib.sha256((FOLDER / name).read_bytes()).hexdigest() == SHA256[name]


@pytest.mark.req("REQ-17")
def test_docs_loads_nothing_from_another_host(client: TestClient):
    page = client.get("/docs")

    assert page.status_code == 200
    assert re.findall(r"""(?:src|href)=["']([^"']+)""", page.text) == [
        "/docs/swagger-ui.css",
        "data:,",
        "/docs/swagger-ui-bundle.js",
    ]
    assert "https://" not in page.text
    assert "color-scheme:light" in page.text
    assert "default-src 'none'" in page.headers["Content-Security-Policy"]


@pytest.mark.req("REQ-17")
@pytest.mark.parametrize(("name", "kind"), swagger.ASSETS.items())
def test_docs_assets_are_served(client: TestClient, name: str, kind: str):
    asset = client.get(f"/docs/{name}")

    assert (asset.status_code, asset.headers["content-type"].split(";")[0]) == (200, kind)


@pytest.mark.req("REQ-17")
@pytest.mark.parametrize("path", ["/docs/LICENSE", "/docs/__init__.py", "/docs/..%2fapp.py", "/redoc"])
def test_nothing_else_is_served(client: TestClient, path: str):
    assert client.get(path).status_code == 404
