"""Servers started from the environment run behind the offline guard unless the config turns it off."""

from __future__ import annotations

import asyncio
import socket
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("mcp")

from fastapi.testclient import TestClient
from mcp.shared.memory import create_connected_server_and_client_session

from adapters.api.app import app_from_env, create_app
from adapters.mcp.core import build_from_env, create_server
from security import NetworkBlockedError, install_network_guard, network_guard_active, uninstall_network_guard
from wiring import ReaderConfig, build_service


@pytest.fixture(autouse=True)
def guard_off() -> Iterator[None]:
    """Start unguarded and put the process-wide guard back as it was (CLI tests leave it on)."""
    before = network_guard_active()
    uninstall_network_guard()
    yield
    uninstall_network_guard()
    if before:
        install_network_guard()


def toml(tmp_path: Path, extra: str = "") -> Path:
    path = tmp_path / "c.toml"
    path.write_text(f'out_dir = "{tmp_path / "out"}"\nrecipes_dir = "{tmp_path / "recipes"}"\n{extra}\n')
    return path


def run_api(app: Any) -> bool:
    """Whether the guard is on while the app runs."""
    with TestClient(app, base_url="http://localhost") as client:
        assert client.get("/health/live").status_code == 200
        return network_guard_active()


def run_mcp(server: Any) -> bool:
    async def go() -> bool:
        async with create_connected_server_and_client_session(server._mcp_server):
            return network_guard_active()

    return asyncio.run(go())


def from_env(interface: str, path: Path, monkeypatch: pytest.MonkeyPatch) -> bool:
    """The guard is lazy: building the server installs nothing."""
    if interface == "mcp":
        server = build_from_env(str(path), [])
        assert not network_guard_active()
        return run_mcp(server)
    monkeypatch.setenv("OCR_READER_CONFIG", str(path))
    app = app_from_env()
    assert not network_guard_active()
    return run_api(app)


@pytest.mark.req("REQ-23")
@pytest.mark.parametrize("interface", ["api", "mcp"])
@pytest.mark.parametrize("preset", ["", 'preset = "m1-32gb"'], ids=["plain", "preset"])
def test_guard_is_on_by_default(interface: str, preset: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    assert from_env(interface, toml(tmp_path, preset), monkeypatch)
    with pytest.raises(NetworkBlockedError):
        socket.getaddrinfo("example.com", 443)


@pytest.mark.req("REQ-23")
@pytest.mark.parametrize("interface", ["api", "mcp"])
def test_an_explicit_false_wins(interface: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    assert not from_env(interface, toml(tmp_path, "offline_guard = false"), monkeypatch)


@pytest.mark.req("REQ-23")
@pytest.mark.parametrize("interface", ["api", "mcp"])
def test_no_config_file_is_guarded_too(interface: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """The default out_dir is relative."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("OCR_READER_CONFIG", raising=False)
    assert run_mcp(build_from_env(None, [])) if interface == "mcp" else run_api(app_from_env())


@pytest.mark.req("REQ-23")
def test_embedded_use_stays_unguarded(tmp_path: Path):
    cfg = ReaderConfig.from_toml(toml(tmp_path))
    assert not run_api(create_app(config=cfg))
    service: Any = build_service(cfg)
    with service:
        assert not run_mcp(create_server(service))
