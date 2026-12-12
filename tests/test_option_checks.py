"""REST, MCP and CLI refuse the same bad currency and time limit before any work starts."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("mcp")

from adapters.api.app import create_app
from adapters.mcp.server import create_server

from . import test_api as api
from . import test_cli as cli
from . import test_mcp as mcp

BAD_CURRENCIES = ["sek", "kronor", "SE", "=A1"]


@pytest.fixture
def svc() -> api.Probe:
    return api.make_service(api.RunsStub())


@pytest.fixture
def client(svc: api.Probe):
    with api.LocalClient(create_app(service_factory=lambda: api.as_service(svc))) as c:
        yield c


def refused(r: Any, field: str) -> bool:
    assert r.status_code == 400
    error = r.json()["error"]
    assert error["code"] == "invalid_request"
    assert field in error["message"]
    assert set(error) == {"code", "message", "hint", "retryable"}
    return True


@pytest.mark.req("REQ-16")
@pytest.mark.parametrize("currency", BAD_CURRENCIES)
def test_api_parse_refuses_a_bad_currency(client: api.LocalClient, svc: api.Probe, currency: str):
    r = client.post("/v1/statements/parse", data={"default_currency": currency}, **api.upload(*api.csv_file()))
    refused(r, "default_currency")
    assert svc.seen == []


@pytest.mark.req("REQ-16")
@pytest.mark.parametrize("timeout_s", ["0", "-1", "nan", "inf"])
def test_api_parse_refuses_a_bad_time_limit(client: api.LocalClient, svc: api.Probe, timeout_s: str):
    r = client.post("/v1/statements/parse", data={"timeout_s": timeout_s}, **api.upload(*api.csv_file()))
    refused(r, "timeout_s")
    assert svc.seen == []


@pytest.mark.req("REQ-16")
def test_api_parse_keeps_good_values(client: api.LocalClient, svc: api.Probe):
    data = {"default_currency": "SEK", "timeout_s": "30"}
    assert client.post("/v1/statements/parse", data=data, **api.upload(*api.csv_file())).status_code == 200
    assert (svc.seen[0].options.default_currency, svc.seen[0].options.timeout_s) == ("SEK", 30.0)


@pytest.mark.req("REQ-16")
@pytest.mark.parametrize("currency", BAD_CURRENCIES)
def test_api_validate_refuses_a_bad_currency_in_json_and_query(client: api.LocalClient, currency: str):
    text = api.csv_file()[1].decode()
    assert refused(
        client.post("/v1/statements/validate", json={"csv": text, "default_currency": currency}), "default_currency"
    )
    raw = client.post(
        "/v1/statements/validate",
        params={"default_currency": currency}, content=text.encode(), headers={"Content-Type": "text/csv"},
    )  # fmt: skip
    assert refused(raw, "default_currency")


@pytest.mark.req("REQ-16")
def test_mcp_validate_refuses_a_bad_currency(tmp_path: Path):
    service = mcp.make_service(tmp_path / "runs.db")
    server = create_server(mcp.as_service(service), allowed_roots=[tmp_path], run_db=tmp_path / "runs.db")
    text = mcp.csv_file()[1].decode()
    err = mcp.error_of(mcp.call(server, "validate_statement_csv", csv_text=text, default_currency="kronor"))
    assert err["code"] == "invalid_request"
    assert "default_currency" in err["message"]
    good = mcp.call(server, "validate_statement_csv", csv_text=text, default_currency="SEK")
    assert mcp.data_of(good)["rows"] == 6


@pytest.mark.req("REQ-16")
def test_cli_validate_refuses_a_bad_currency(tmp_path: Path):
    path = tmp_path / "hb_export.csv"
    path.write_bytes(api.csv_file()[1])
    out = ["--out", str(tmp_path / "out")]
    res = cli.run("validate", str(path), "--currency", "kronor", *out)
    assert res.exit_code == 64
    assert json.loads(res.stdout)["error"]["code"] == "invalid_request"
    assert cli.run("validate", str(path), "--currency", "SEK", *out).exit_code == 0
