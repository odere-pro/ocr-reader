"""Readiness checks behind GET /health/ready (run DB write+read in WAL, local model server probe)."""

from __future__ import annotations

import sqlite3
from typing import Any

import httpx
import pytest

from adapters.banks.toml_registry import TomlBankRegistry
from adapters.models.http import ModelServerCheck, ProviderError
from adapters.readers import FileReader
from adapters.recipes import MemoryRecipeStore
from adapters.store.memory import MemoryArtifactStore
from adapters.telemetry.run_lookup import SqliteReadinessCheck
from application.pipeline import ParseStatementService
from application.ports import CheckReadiness
from wiring import ReaderConfig, build_service


class Stub:
    def __init__(self, name: str, error: Exception | None = None) -> None:
        self.name, self.error = name, error

    def check(self) -> str:
        if self.error is not None:
            raise self.error
        return "ok"


def service(*checks: Any) -> ParseStatementService:
    return ParseStatementService(
        reader=FileReader(), store=MemoryArtifactStore(), banks=TomlBankRegistry(), recipes=MemoryRecipeStore(),
        checks=checks,
    )  # fmt: skip


@pytest.mark.req("REQ-16")
def test_service_is_the_readiness_port_and_runs_every_check():
    svc = service(Stub("a"), Stub("b", OSError("disk gone")), Stub("c"))
    assert isinstance(svc, CheckReadiness)
    got = svc.ready()
    assert got.ready is False
    assert got.failing == ["b"]
    assert [c.ok for c in got.checks] == [True, False, True]
    assert "OSError" in got.checks[1].detail
    assert "disk gone" in got.checks[1].detail


@pytest.mark.req("REQ-16")
def test_service_with_passing_checks_is_ready_and_closed_service_is_not():
    svc = service(Stub("a"))
    assert svc.ready().ready is True
    svc.close()
    got = svc.ready()
    assert got.ready is False
    assert "service" in got.failing


@pytest.mark.req("REQ-16")
def test_sqlite_check_writes_and_reads_in_wal(tmp_path):
    """The check is repeatable."""
    db = tmp_path / "runs.db"
    check = SqliteReadinessCheck(db)
    assert check.name == "run_db"
    assert "wal" in check.check()
    assert check.check()
    conn = sqlite3.connect(db)
    assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    conn.close()


@pytest.mark.req("REQ-16")
def test_sqlite_check_fails_when_the_db_cannot_be_written(tmp_path):
    (tmp_path / "dir.db").mkdir()
    with pytest.raises(sqlite3.Error):
        SqliteReadinessCheck(tmp_path / "dir.db").check()


def _client(handler: Any) -> httpx.Client:
    return httpx.Client(base_url="http://127.0.0.1:11434", transport=httpx.MockTransport(handler))


@pytest.mark.req("REQ-16")
def test_ollama_check_reads_version_and_loaded_models():
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.path)
        if request.url.path == "/api/version":
            return httpx.Response(200, json={"version": "0.12.3"})
        return httpx.Response(200, json={"models": [{"name": "qwen", "size_vram": 6_000_000_000}]})

    detail = ModelServerCheck(_client(handler), "ollama", timeout_s=1.0).check()
    assert seen == ["/api/version", "/api/ps"]
    assert "0.12.3" in detail
    assert "qwen" in detail


@pytest.mark.req("REQ-16")
@pytest.mark.parametrize("fail", ["/api/version", "/api/ps"])
def test_ollama_check_fails_on_either_endpoint(fail):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == fail:
            return httpx.Response(500, text="boom")
        return httpx.Response(200, json={"version": "1", "models": []})

    with pytest.raises(ProviderError, match=fail):
        ModelServerCheck(_client(handler), "ollama", timeout_s=1.0).check()


@pytest.mark.req("REQ-16")
def test_model_check_fails_when_the_server_is_down():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    with pytest.raises(ProviderError, match="unreachable"):
        ModelServerCheck(_client(handler), "ollama", timeout_s=1.0).check()


@pytest.mark.req("REQ-16")
def test_openai_check_lists_models():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/models"
        return httpx.Response(200, json={"data": [{"id": "m"}]})

    assert "m" in ModelServerCheck(_client(handler), "openai", timeout_s=1.0).check()


@pytest.mark.req("REQ-16")
def test_wired_service_checks_run_db_and_model_server(tmp_path):
    """Nothing listens on port 9."""
    cfg = ReaderConfig(
        out_dir=tmp_path, recipes_dir=tmp_path / "r", verify_model_server=False, base_url="http://127.0.0.1:9"
    )
    with build_service(cfg) as svc:
        got = svc.ready()
    names = [c.name for c in got.checks]
    assert names == ["run_db", "model_server"]
    assert got.checks[0].ok is True
    assert got.checks[1].ok is False
    assert got.failing == ["model_server"]
