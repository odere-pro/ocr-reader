"""CLI, HTTP API and MCP return the same normalised transactions and report for the same CSV fixture."""

from __future__ import annotations

import asyncio
import base64
import io
import json
import zipfile
from pathlib import Path
from typing import Any, NamedTuple

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("multipart")
pytest.importorskip("mcp")

from fastapi.testclient import TestClient
from mcp.shared.memory import create_connected_server_and_client_session
from typer.testing import CliRunner

from adapters.api.app import create_app
from adapters.cli.app import app as cli_app
from adapters.mcp.server import create_server
from application.ports import ParseRequest
from ocr_reader import ReaderConfig, parse_statement

from .test_api import RunsStub, csv_file, make_service
from .test_bank_file_statements import IBAN_A, IBAN_B, ONE, TWO
from .test_camt053 import _doc as camt_doc

RUN_SPECIFIC = {"run_id", "job_id", "trace_id", "interface", "created", "timings", "idempotency_key", "location"}
SUMMARY = (
    "bank", "account", "accounts", "currency", "period_start", "period_end", "opening_balance", "closing_balance",
)  # fmt: skip


class LocalClient(TestClient):
    """TestClient on a loopback Host (the API rejects ``testserver``)."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        kwargs.setdefault("base_url", "http://localhost")
        super().__init__(*args, **kwargs)


class Outputs(NamedTuple):
    """Field `summary` holds what the MCP parse_statement tool exposes of the report."""

    report: dict[str, Any]
    transactions: list[dict[str, Any]]
    csv: str
    summary: dict[str, Any]


def normalise(value: Any) -> Any:
    """Drop run-specific fields (ids, trace, interface, timings, paths) at any depth."""
    if isinstance(value, dict):
        return {k: normalise(v) for k, v in value.items() if k not in RUN_SPECIFIC}
    if isinstance(value, list):
        return [normalise(v) for v in value]
    return value


def service() -> Any:
    """The test_api probe service (its run lookup stub is typed looser than the inbound-port union)."""
    return make_service(RunsStub())


def via_cli(tmp_path: Path, name: str, data: bytes, *args: str) -> Outputs:
    src, out = tmp_path / name, tmp_path / "out"
    src.write_bytes(data)
    result = CliRunner().invoke(cli_app, ["parse", str(src), "--out", str(out), "--no-agents", "--no-learn", *args])
    assert result.exit_code == 0, result.output
    job = next(out.glob("*/report.json")).parent
    report = json.loads((job / "report.json").read_text())
    return Outputs(report, report["transactions"], (job / "parsed.csv").read_text(), report)


def via_api(name: str, data: bytes, **form: Any) -> Outputs:
    svc = service()
    with LocalClient(create_app(service_factory=lambda: svc)) as client:
        r = client.post("/v1/statements/parse", files={"file": (name, data, "text/csv")}, data=form)
        assert r.status_code == 200, r.text
        body = r.json()
        page = client.get(f"/v1/jobs/{body['job_id']}/transactions", params={"limit": 100})
        assert page.status_code == 200, page.text
    assert normalise(page.json()["items"]) == normalise(body["report"]["transactions"])
    return Outputs(body["report"], body["report"]["transactions"], body["csv"], body["report"])


def via_mcp(name: str, data: bytes, **options: Any) -> Outputs:
    server = create_server(service(), allowed_roots=[])
    b64 = base64.b64encode(data).decode()

    async def go() -> tuple[Any, Any]:
        async with create_connected_server_and_client_session(server._mcp_server) as client:
            parsed = await client.call_tool("parse_statement", {"content_base64": b64, "filename": name, **options})
            assert not parsed.isError, parsed.content
            job_id = (parsed.structuredContent or {})["job_id"]
            page = await client.call_tool("get_statement_transactions", {"job_id": job_id, "limit": 100})
            assert not page.isError, page.content
            return parsed.structuredContent, page.structuredContent

    parsed, page = asyncio.run(go())
    assert page["total"] == len(page["items"]) == parsed["total_rows"]
    assert normalise(page["items"]) == normalise(parsed["preview"])
    return Outputs({}, page["items"], "", parsed)


@pytest.fixture(scope="module")
def results(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Outputs]:
    name, data = csv_file()
    return {
        "cli": via_cli(tmp_path_factory.mktemp("cli"), name, data),
        "api": via_api(name, data),
        "mcp": via_mcp(name, data),
    }


@pytest.mark.req("REQ-15")
def test_fixture_is_non_trivial(results: dict[str, Outputs]):
    assert len(results["cli"].transactions) == 6
    assert results["cli"].report["bank"]["name"] == "Handelsbanken"


@pytest.mark.req("REQ-15")
@pytest.mark.parametrize("other", ["api", "mcp"])
def test_transactions_are_identical_to_the_cli(results: dict[str, Outputs], other: str):
    assert normalise(results[other].transactions) == normalise(results["cli"].transactions)


@pytest.mark.req("REQ-15")
def test_report_is_identical_between_cli_and_api(results: dict[str, Outputs]):
    assert normalise(results["api"].report) == normalise(results["cli"].report)


@pytest.mark.req("REQ-15")
def test_mcp_summary_matches_the_report(results: dict[str, Outputs]):
    summary, report = results["mcp"].summary, results["cli"].report
    for key in SUMMARY:
        assert summary[key] == report[key], key
    assert summary["total_rows"] == len(report["transactions"])


@pytest.mark.req("REQ-15")
def test_csv_is_identical_between_cli_and_api(results: dict[str, Outputs]):
    assert results["api"].csv == results["cli"].csv


@pytest.mark.req("REQ-15")
def test_library_service_equals_the_api(results: dict[str, Outputs]):
    """The service called directly (what the library wraps) gives the report that POST /v1/statements/parse returns."""
    name, data = csv_file()
    direct = service().parse(ParseRequest(data=data, filename=name))
    assert direct.metadata.status != "failed", direct.metadata.error
    report = json.loads(direct.report.model_dump_json())
    assert normalise(report) == normalise(results["api"].report)
    assert direct.csv == results["api"].csv


@pytest.mark.req("REQ-15")
def test_library_entry_point_equals_the_api(results: dict[str, Outputs], tmp_path: Path):
    """ocr_reader.parse_statement (the public library function) gives the report and CSV the API returns."""
    name, data = csv_file()
    config = ReaderConfig(out_dir=tmp_path / "out", recipes_dir=tmp_path / "recipes", verify_model_server=False)
    result = parse_statement(data, filename=name, config=config)
    assert result.metadata.status != "failed", result.metadata.error
    report = json.loads(result.report.model_dump_json())
    assert normalise(report) == normalise(results["api"].report)
    assert result.csv == results["api"].csv


@pytest.mark.req("REQ-10")
def test_a_file_with_two_accounts_reads_the_same_everywhere(tmp_path: Path):
    data = camt_doc(ONE, TWO.replace(IBAN_A, IBAN_B))
    cli, api, mcp = via_cli(tmp_path, "t.xml", data), via_api("t.xml", data), via_mcp("t.xml", data)
    assert [a["account"]["iban"] for a in cli.report["accounts"]] == [IBAN_A, IBAN_B]
    assert [t["account_index"] for t in cli.transactions] == [0, 0, 1, 1]
    assert normalise(api.report) == normalise(cli.report)
    assert normalise(mcp.transactions) == normalise(cli.transactions)
    assert {k: mcp.summary[k] for k in SUMMARY} == {k: cli.report[k] for k in SUMMARY}
    assert api.csv == cli.csv


AMBIGUOUS = b"date,description,amount\n03/04/2026,Coffee,-12.50\n03/05/2026,Salary,100.00\n03/06/2026,Rent,-50.00\n"


@pytest.mark.req("REQ-15")
def test_date_order_and_currency_options_read_the_same_everywhere(tmp_path: Path):
    """No bank, no currency and ambiguous dates: only the options decide, and they decide alike in CLI, API and MCP."""
    options = {"day_first": False, "default_currency": "NOK", "timeout_s": 60, "use_cache": False}
    cli = via_cli(tmp_path, "x.csv", AMBIGUOUS, "--month-first", "--currency", "NOK", "--timeout", "60")
    api = via_api("x.csv", AMBIGUOUS, **options, use_agents=False)
    mcp = via_mcp("x.csv", AMBIGUOUS, **options, use_agents=False)
    assert [t["booking_date"] for t in cli.transactions] == ["2026-03-04", "2026-03-05", "2026-03-06"]
    assert {t["currency"] for t in cli.transactions} == {"NOK"}
    assert normalise(api.transactions) == normalise(cli.transactions)
    assert normalise(mcp.transactions) == normalise(cli.transactions)


@pytest.mark.req("REQ-06")
def test_zip_bomb_fails_through_the_real_parse_path():
    """A tiny xlsx-shaped zip that inflates past the ratio cap is refused before any sheet is read.

    The code reports unsupported_file (UnsupportedFile in readers/detect.py), not file_too_large.
    """
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("xl/workbook.xml", b"\0" * (5 * 1024 * 1024))
    bomb = buf.getvalue()
    assert len(bomb) < 20_000
    result = service().parse(ParseRequest(data=bomb, filename="bomb.xlsx"))
    assert result.metadata.status == "failed"
    assert result.metadata.error_code == "unsupported_file"
    assert "zip bomb" in (result.metadata.error or "")


@pytest.mark.req("REQ-18")
def test_mcp_refuses_a_path_outside_the_allowed_roots(tmp_path: Path):
    server = create_server(service(), allowed_roots=[tmp_path])

    async def go() -> Any:
        async with create_connected_server_and_client_session(server._mcp_server) as client:
            return await client.call_tool("inspect_statement", {"file_path": "/etc/passwd"})

    result = asyncio.run(go())
    assert result.isError, result.content
    assert (result.structuredContent or {})["code"] == "invalid_request"
