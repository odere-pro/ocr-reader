"""No host path leaves the MCP server: artifact names only, and no path inside a failed run's message or metadata."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("mcp")

from adapters.banks.toml_registry import TomlBankRegistry
from adapters.mcp import resources
from adapters.mcp.server import create_server
from adapters.recipes import MemoryRecipeStore
from adapters.store.fs import FsArtifactStore
from domain.errors import ERROR_SPECS

from .test_mcp import Probe, as_service, call, csv_file, csv_name, data_of, error_of, make_service, read


@pytest.fixture
def root(tmp_path: Path) -> Path:
    folder = tmp_path / "root"
    folder.mkdir()
    name, data = csv_file()
    (folder / name).write_bytes(data)
    return folder


@pytest.fixture
def svc(tmp_path: Path) -> Probe:
    service = make_service(tmp_path / "runs.db")
    service.store = FsArtifactStore(tmp_path / "out")  # type: ignore[assignment]
    return service


def server_for(svc: Probe, root: Path) -> Any:
    return create_server(as_service(svc), allowed_roots=[root], run_db=root.parent / "runs.db")


@pytest.mark.req("REQ-18")
@pytest.mark.parametrize("use_cache", [False, True])
def test_parse_returns_artifact_names_and_no_host_path(svc: Probe, root: Path, use_cache: bool):
    server, path = server_for(svc, root), str(root / csv_name(root))
    data_of(call(server, "parse_statement", file_path=path))
    result = call(server, "parse_statement", file_path=path, use_cache=use_cache)
    artifacts = data_of(result)["artifacts"]
    assert artifacts == sorted(artifacts)
    assert {"csv", "metadata", "report"} <= set(artifacts)
    assert str(root.parent) not in result.model_dump_json()


class BrokenStore(FsArtifactStore):
    """A disk that refuses writes, with the path in the error as the OS reports it."""

    refuse = "parsed.csv"

    def save_bytes(self, job_id: str, name: str, data: bytes) -> str:
        if name.startswith(self.refuse):
            raise PermissionError(13, "Permission denied", str(self.root / name))
        return super().save_bytes(job_id, name, data)


@pytest.mark.req("REQ-18")
def test_storage_failure_names_no_host_path(svc: Probe, root: Path):
    store = BrokenStore(root.parent / "out")
    svc.store = store  # type: ignore[assignment]
    result = call(server_for(svc, root), "parse_statement", file_path=str(root / csv_name(root)))
    err = error_of(result)
    assert (err["code"], err["hint"]) == ("storage_error", ERROR_SPECS["storage_error"].hint)
    assert err["run_id"]
    assert str(root.parent) not in result.model_dump_json()


@pytest.mark.req("REQ-18")
def test_document_error_keeps_its_message(svc: Probe, root: Path):
    (root / "x.bin").write_bytes(b"\x00\x01\x02" * 50)
    err = error_of(call(server_for(svc, root), "parse_statement", file_path=str(root / "x.bin")))
    assert err["code"] == "unsupported_file"
    assert "x.bin" in err["message"]


@pytest.mark.req("REQ-18")
def test_metadata_resources_name_no_host_path(svc: Probe, root: Path, monkeypatch: pytest.MonkeyPatch):
    secret = "/Users/someone/bin/ollama"
    environment = svc.environment
    monkeypatch.setattr(svc, "environment", lambda: environment().model_copy(update={"model_server": secret}))
    server = server_for(svc, root)
    run = data_of(call(server, "parse_statement", file_path=str(root / csv_name(root))))
    for uri in (f"runs/{run['run_id']}", f"jobs/{run['job_id']}"):
        meta = read(server, f"ocr-reader://{uri}/metadata")
        assert meta["environment"]["model_server"] == "ollama"
        assert "/Users/someone" not in json.dumps(meta)
        assert str(root.parent) not in json.dumps(meta)


@pytest.mark.req("REQ-18")
@pytest.mark.parametrize(
    "uri", ["banks", "recipes", "runs/recent", "runs/0123456789abcdef/metadata", "jobs/0123456789abcdef/metadata"]
)
def test_a_resource_that_cannot_be_read_names_no_host_path(
    svc: Probe, root: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, uri: str
):
    """The detail stays in the local log."""

    def denied(*args: object, **kwargs: object) -> Any:
        raise PermissionError(13, "Permission denied", "/Users/someone/private")

    banks, recipes = TomlBankRegistry(), MemoryRecipeStore()
    monkeypatch.setattr(banks, "rules", denied)
    monkeypatch.setattr(recipes, "list", denied)
    monkeypatch.setattr(svc, "get_run", denied)
    monkeypatch.setattr(resources, "open_read_only", denied)
    db = root.parent / "runs.db"
    server = create_server(as_service(svc), allowed_roots=[root], banks=banks, recipes=recipes, run_db=db)
    err = read(server, f"ocr-reader://{uri}")["error"]
    assert err == {"code": "internal", "message": "Unexpected error.", "retryable": err["retryable"],
                   "hint": ERROR_SPECS["internal"].hint}  # fmt: skip
    assert "/Users/someone/private" in caplog.text


@pytest.mark.req("REQ-18")
@pytest.mark.parametrize("code", ["internal", "storage_error"])
def test_internal_and_storage_messages_are_private(code: str):
    assert "/Users/someone" not in resources.public_error(code, "denied: '/Users/someone/out'")


@pytest.mark.req("REQ-18")
def test_untrusted_server_message_is_private():
    assert "/opt/x/ssh" not in resources.public_error("untrusted_server", "port 1 is served by '/opt/x/ssh'")
    assert resources.public_error("no_table_found", "no table") == "no table"
    assert resources.public_error("timeout", None) == "The run failed."


@pytest.mark.req("REQ-18")
def test_missing_environment_is_kept():
    assert resources.public_metadata({"environment": None, "error": None}) == {"environment": None, "error": None}
    assert resources.public_metadata(None) is None
