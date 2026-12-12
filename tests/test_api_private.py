"""No host path leaves the REST API: not in a failed run's message, not in run metadata."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("multipart")

from adapters.api.app import create_app
from adapters.store.fs import FsArtifactStore
from application.public_view import public_error, public_metadata
from domain.errors import ERROR_SPECS

from .test_api import LocalClient, Probe, RunsStub, as_service, csv_file, make_service, upload

SERVER = "/Users/someone/bin/ollama"


class DeniedFolder(FsArtifactStore):
    """A disk that refuses the first write, with the path in the error as the OS reports it."""

    def save_bytes(self, job_id: str, name: str, data: bytes) -> str:
        raise PermissionError(13, "Permission denied", str(self.root / name))


@pytest.fixture
def svc(monkeypatch: pytest.MonkeyPatch) -> Probe:
    service = make_service(RunsStub())
    environment = service.environment
    monkeypatch.setattr(service, "environment", lambda: environment().model_copy(update={"model_server": SERVER}))
    return service


@pytest.fixture
def client(svc: Probe):
    with LocalClient(create_app(service_factory=lambda: as_service(svc))) as c:
        yield c


@pytest.mark.req("REQ-17")
def test_parse_and_run_metadata_name_the_model_server_program_only(client: LocalClient, svc: Probe):
    ok = client.post("/v1/statements/parse", **upload(*csv_file()))
    assert ok.status_code == 200
    stored = ok.json()["metadata"]
    svc.runs.runs["abc"] = stored | {"environment": stored["environment"] | {"model_server": SERVER}}  # type: ignore[union-attr]
    run = client.get("/v1/runs/abc")
    for r, meta in ((ok, ok.json()["metadata"]), (run, run.json())):
        assert meta["environment"]["model_server"] == "ollama"
        assert "/Users/someone" not in r.text


@pytest.mark.req("REQ-17")
@pytest.mark.parametrize("code", ["internal", "storage_error", "untrusted_server"])
def test_failed_run_hides_detail_that_can_quote_a_path(client: LocalClient, svc: Probe, code: str):
    svc.fail_with, svc.fail_message = code, "port 1 is served by '/opt/x/ssh'"
    r = client.post("/v1/statements/parse", **upload(*csv_file()))
    body = r.json()
    assert r.status_code == ERROR_SPECS[code].http_status
    assert (body["problem"]["code"], body["error_code"]) == (code, code)
    assert body["problem"]["message"] == body["error"] == "The run failed."
    assert body["problem"]["hint"] == ERROR_SPECS[code].hint
    assert "/opt/x" not in r.text
    assert SERVER not in r.text


@pytest.mark.req("REQ-17")
def test_stored_failed_run_hides_the_same_detail(client: LocalClient, svc: Probe):
    svc.runs.runs["abc"] = {"run_id": "abc", "error_code": "internal", "error": "OSError: /opt/x"}  # type: ignore[union-attr]
    assert client.get("/v1/runs/abc").json() == {"run_id": "abc", "error_code": "internal", "error": "The run failed."}


@pytest.mark.req("REQ-17")
def test_real_storage_failure_names_no_host_path(client: LocalClient, svc: Probe, tmp_path: Path):
    svc.store = DeniedFolder(tmp_path / "out")  # type: ignore[assignment]
    r = client.post("/v1/statements/parse", **upload(*csv_file()))
    assert r.json()["problem"]["code"] == "storage_error"
    assert r.json()["run_id"]
    assert str(tmp_path) not in json.dumps(r.json())


@pytest.mark.req("REQ-17")
def test_document_error_keeps_its_message(client: LocalClient):
    r = client.post("/v1/statements/parse", **upload("x.bin", b"\x00\x01\x02" * 50))
    assert r.json()["problem"]["code"] == "unsupported_file"
    assert "x.bin" in r.json()["problem"]["message"]


@pytest.mark.req("REQ-17")
def test_public_error_keeps_a_document_message_only():
    assert "/opt/x/ssh" not in public_error("untrusted_server", "port 1 is served by '/opt/x/ssh'")
    assert public_error("no_table_found", "no table") == "no table"
    assert public_error("timeout", None) == "The run failed."


@pytest.mark.req("REQ-17")
def test_missing_environment_is_kept():
    assert public_metadata({"environment": None, "error": None}) == {"environment": None, "error": None}
    assert public_metadata(None) is None
