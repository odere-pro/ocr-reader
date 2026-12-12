"""The MCP adapter: tools, resources, bounded previews, path sandbox, error hints, transports, CLI commands."""

from __future__ import annotations

import ast
import asyncio
import base64
import json
import sys
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any, cast

import pytest

pytest.importorskip("mcp")

from mcp.shared.memory import create_connected_server_and_client_session
from typer.testing import CliRunner

from adapters.banks.toml_registry import TomlBankRegistry
from adapters.cli.app import app as cli_app
from adapters.mcp.sandbox import PathSandbox
from adapters.mcp.server import MAX_PREVIEW_ROWS, create_server, run_server
from adapters.mcp.tools import Service
from adapters.readers import FileReader
from adapters.recipes import MemoryRecipeStore
from adapters.store.memory import MemoryArtifactStore
from adapters.telemetry.run_lookup import SqliteRunLookup
from adapters.telemetry.sqlite import SqliteRunStore
from application.pipeline import ParseStatementService
from application.ports import ParseOptions, ParseRequest, ParseResult
from application.settings import EngineSettings
from domain.errors import ERROR_SPECS, InvalidRequest

MCP_DIR = Path(__file__).parents[1] / "src" / "adapters" / "mcp"


Row = tuple[str, str, Decimal, Decimal]  # date, text, amount, running balance


def txns(n: int = 6) -> list[Row]:
    balance, out = Decimal("1000.00"), []
    for i in range(n):
        amount = Decimal("-12.50") if i % 2 else Decimal("100.00")
        balance += amount
        out.append(((date(2026, 1, 1) + timedelta(days=i)).isoformat(), f"Shop {i}", amount, balance))
    return out


def hb_csv(rows: list[Row]) -> bytes:
    """A Handelsbanken-style export of ``rows`` (decimal comma)."""
    lines = ["Reskontradatum;Transaktionsdatum;Text;Belopp;Saldo;Meddelande"]
    lines += [f"{d};{d};{text};{amount};{balance};".replace(".", ",") for d, text, amount, balance in rows]
    return ("\n".join(lines) + "\n").encode()


def csv_file(n: int = 6) -> tuple[str, bytes]:
    return "hb_export.csv", hb_csv(txns(n))


class Probe(ParseStatementService):
    seen: list[ParseRequest]
    fail_with: str | None = None

    def parse(self, request: ParseRequest, **kw: Any) -> ParseResult:
        self.seen.append(request)
        result = super().parse(request, **kw)
        if self.fail_with:
            meta = result.metadata.model_copy(update={"status": "failed", "error_code": self.fail_with, "error": "x"})
            result = ParseResult(job_id=result.job_id, report=result.report, metadata=meta, csv="", artifacts={})
        return result


def as_service(svc: Probe) -> Service:
    """``Service`` is a nominal class over the five ports; ``Probe`` implements all of them."""
    return cast(Service, svc)


def make_service(db: Path | None = None) -> Probe:
    store = SqliteRunStore(db) if db else None
    svc = Probe(
        reader=FileReader(dpi=72),
        store=MemoryArtifactStore(),
        banks=TomlBankRegistry(),
        ocr=None,
        llm=None,
        recipes=MemoryRecipeStore(),
        recorder=store,
        runs=SqliteRunLookup(db) if db else None,
        settings=EngineSettings(model="vis"),
    )
    svc.seen = []
    return svc


@pytest.fixture
def root(tmp_path: Path) -> Path:
    r = tmp_path / "root"
    r.mkdir()
    name, data = csv_file()
    (r / name).write_bytes(data)
    return r


@pytest.fixture
def svc(tmp_path: Path) -> Probe:
    return make_service(tmp_path / "runs.db")


@pytest.fixture
def server(svc: Probe, root: Path, tmp_path: Path):
    return create_server(as_service(svc), allowed_roots=[root], run_db=tmp_path / "runs.db")


def run_async(coro: Any) -> Any:
    return asyncio.run(coro)


def call(server: Any, name: str, **args: Any) -> Any:
    async def go() -> Any:
        async with create_connected_server_and_client_session(server._mcp_server) as client:
            return await client.call_tool(name, args)

    return run_async(go())


def data_of(result: Any) -> dict[str, Any]:
    assert not result.isError, result.content
    return result.structuredContent


def error_of(result: Any) -> dict[str, Any]:
    assert result.isError
    return json.loads(result.content[0].text)


def read(server: Any, uri: str) -> Any:
    async def go() -> Any:
        async with create_connected_server_and_client_session(server._mcp_server) as client:
            return await client.read_resource(uri)  # type: ignore[arg-type]

    return json.loads(run_async(go()).contents[0].text)


def csv_name(root: Path) -> str:
    return next(root.iterdir()).name


# ------------------------------------------------------------------ surface


@pytest.mark.req("REQ-18")
def test_lists_the_documented_tools_and_resources(server):
    async def go() -> tuple[set[str], set[str], set[str]]:
        async with create_connected_server_and_client_session(server._mcp_server) as c:
            tools = {t.name for t in (await c.list_tools()).tools}
            res = {str(r.uri) for r in (await c.list_resources()).resources}
            tpl = {t.uriTemplate for t in (await c.list_resource_templates()).resourceTemplates}
            return tools, res, tpl

    tools, res, tpl = run_async(go())
    assert tools == {"inspect_statement", "parse_statement", "get_statement_transactions", "validate_statement_csv"}
    assert res == {"ocr-reader://banks", "ocr-reader://recipes", "ocr-reader://runs/recent"}
    assert tpl == {"ocr-reader://jobs/{job_id}/metadata", "ocr-reader://runs/{run_id}/metadata"}


@pytest.mark.req("REQ-18")
def test_module_exposes_a_server_object_for_mcp_dev():
    from adapters.mcp import server as module

    assert module.mcp.name == "ocr-reader"  # `mcp dev` looks for `mcp`, `server` or `app`
    assert module.server is module.mcp


# ------------------------------------------------------------------ path sandbox


@pytest.mark.req("REQ-18")
def test_sandbox_accepts_files_inside_and_rejects_escapes(tmp_path: Path, root: Path):
    outside = tmp_path / "secret.txt"
    outside.write_text("x")
    (root / "link.txt").symlink_to(outside)
    (root / "sub").mkdir()
    box = PathSandbox([root])
    inside = root / csv_name(root)
    assert box.resolve(str(inside)) == inside.resolve()
    for bad in (str(root / ".." / "secret.txt"), str(root / "link.txt"), str(outside), str(root / "nope.csv")):
        with pytest.raises(InvalidRequest):
            box.resolve(bad)
    with pytest.raises(InvalidRequest, match="file"):
        box.resolve(str(root / "sub"))


@pytest.mark.req("REQ-18")
def test_sandbox_without_roots_refuses_every_path(root: Path):
    with pytest.raises(InvalidRequest, match="allowed_roots"):
        PathSandbox([]).resolve(str(root / csv_name(root)))


@pytest.mark.req("REQ-18")
def test_sandbox_rejects_missing_root(tmp_path: Path):
    with pytest.raises(InvalidRequest, match="allowed root"):
        PathSandbox([tmp_path / "missing"])


@pytest.mark.req("REQ-18")
def test_tool_refuses_path_outside_roots_with_hint(server, tmp_path: Path):
    other = tmp_path / "other.csv"
    other.write_bytes(csv_file()[1])
    err = error_of(call(server, "inspect_statement", file_path=str(other)))
    assert err["code"] == "invalid_request"
    assert err["hint"] == ERROR_SPECS["invalid_request"].hint
    assert err["retryable"] is False


# ------------------------------------------------------------------ inspect / parse


@pytest.mark.req("REQ-18")
def test_inspect_by_path_and_by_base64(server, root: Path):
    name = csv_name(root)
    by_path = data_of(call(server, "inspect_statement", file_path=str(root / name)))
    assert by_path["file_type"] == "csv"
    assert by_path["filename"] == name
    b64 = base64.b64encode((root / name).read_bytes()).decode()
    by_b64 = data_of(call(server, "inspect_statement", content_base64=b64, filename="x.csv"))
    assert by_b64["sha256"] == by_path["sha256"]
    assert by_b64["data_rows"] == 6


@pytest.mark.req("REQ-18")
def test_input_needs_exactly_one_source(server, root: Path):
    assert error_of(call(server, "inspect_statement"))["code"] == "invalid_request"
    both = {"file_path": str(root / csv_name(root)), "content_base64": "QQ=="}
    assert error_of(call(server, "inspect_statement", **both))["code"] == "invalid_request"
    assert error_of(call(server, "inspect_statement", content_base64="!!notbase64"))["code"] == "invalid_request"


@pytest.mark.req("REQ-18")
def test_parse_returns_summary_with_bounded_preview(server, svc: Probe, root: Path):
    out = data_of(call(server, "parse_statement", file_path=str(root / csv_name(root)), preview_rows=3))
    assert out["status"] in ("ok", "needs_review")
    assert out["total_rows"] == 6
    assert len(out["preview"]) == 3
    assert out["preview_truncated"] is True
    for key in ("job_id", "run_id", "straight_through", "bank", "account", "period_start", "period_end"):
        assert key in out
    for key in ("opening_balance", "closing_balance", "balance_check", "warnings", "artifacts"):
        assert key in out
    assert "transactions" not in out
    req = svc.seen[-1]
    assert req.interface == "mcp"
    assert req.trace_id
    assert req.path is None
    assert req.options.use_agents is True


@pytest.mark.req("REQ-18")
def test_parse_preview_is_capped_and_can_be_empty(tmp_path: Path):
    name, data = csv_file(MAX_PREVIEW_ROWS + 20)
    root = tmp_path / "r"
    root.mkdir()
    (root / name).write_bytes(data)
    srv = create_server(as_service(make_service()), allowed_roots=[root])
    big = data_of(call(srv, "parse_statement", file_path=str(root / name), preview_rows=10_000))
    assert len(big["preview"]) == MAX_PREVIEW_ROWS
    assert big["total_rows"] == MAX_PREVIEW_ROWS + 20
    none = data_of(call(srv, "parse_statement", file_path=str(root / name), preview_rows=0))
    assert none["preview"] == []


@pytest.mark.req("REQ-18")
def test_parse_passes_options_and_distinct_trace_ids(server, svc: Probe, root: Path):
    path = str(root / csv_name(root))
    call(server, "parse_statement", file_path=path, use_agents=False, pages="1-2")
    call(server, "parse_statement", file_path=path)
    first, second = svc.seen[-2:]
    assert first.options.use_agents is False
    assert first.options.pages == "1-2"
    assert first.trace_id != second.trace_id


@pytest.mark.req("REQ-18")
def test_parse_maps_the_reading_options(server, svc: Probe, root: Path):
    path = str(root / csv_name(root))
    data_of(call(server, "parse_statement", file_path=path, day_first=False, default_currency="EUR", timeout_s=30,
                 use_cache=True))  # fmt: skip
    data_of(call(server, "parse_statement", file_path=path))
    given, default = (r.options for r in svc.seen[-2:])
    assert (given.day_first, given.default_currency, given.timeout_s, given.use_cache) == (False, "EUR", 30.0, True)
    assert default == ParseOptions()


@pytest.mark.req("REQ-18")
@pytest.mark.parametrize("bad", [{"default_currency": "eur"}, {"timeout_s": 0}, {"timeout_s": -5}])
def test_parse_refuses_bad_options_before_a_run(server, svc: Probe, root: Path, bad: dict[str, Any]):
    err = error_of(call(server, "parse_statement", file_path=str(root / csv_name(root)), **bad))
    assert err["code"] == "invalid_request"
    assert next(iter(bad)) in err["message"]
    assert svc.seen == []


@pytest.mark.req("REQ-18")
def test_parse_tool_never_controls_learning(server):
    async def go() -> dict[str, Any]:
        async with create_connected_server_and_client_session(server._mcp_server) as c:
            return next(t.inputSchema for t in (await c.list_tools()).tools if t.name == "parse_statement")

    params = set(run_async(go())["properties"])
    assert {"day_first", "default_currency", "timeout_s", "use_cache"} <= params
    assert "learn_recipes" not in params


@pytest.mark.req("REQ-18")
def test_failed_run_becomes_tool_error_with_spec_hint(server, svc: Probe, root: Path):
    svc.fail_with = "model_unavailable"
    err = error_of(call(server, "parse_statement", file_path=str(root / csv_name(root))))
    spec = ERROR_SPECS["model_unavailable"]
    assert err["code"] == "model_unavailable"
    assert err["hint"] == spec.hint
    assert err["retryable"] is True
    assert err["run_id"]


@pytest.mark.req("REQ-18")
def test_typed_errors_carry_code_and_hint(server):
    err = error_of(call(server, "inspect_statement", content_base64=base64.b64encode(b"").decode(), filename="a.csv"))
    assert err["code"] == "empty_file"
    assert err["hint"] == ERROR_SPECS["empty_file"].hint


@pytest.mark.req("REQ-18")
def test_oversized_base64_is_refused_before_decoding(svc: Probe):
    srv = create_server(as_service(svc), allowed_roots=[], max_bytes=100)
    big = base64.b64encode(b"a" * 500).decode()
    assert error_of(call(srv, "inspect_statement", content_base64=big, filename="a.csv"))["code"] == "file_too_large"


@pytest.mark.req("REQ-18")
def test_oversized_file_is_refused(svc: Probe, root: Path):
    srv = create_server(as_service(svc), allowed_roots=[root], max_bytes=100)
    assert error_of(call(srv, "inspect_statement", file_path=str(root / csv_name(root))))["code"] == "file_too_large"


# ------------------------------------------------------------------ transactions / validate


def parsed_job(server, root: Path) -> str:
    return data_of(call(server, "parse_statement", file_path=str(root / csv_name(root)), preview_rows=0))["job_id"]


@pytest.mark.req("REQ-18")
def test_transactions_paginate(server, root: Path):
    job = parsed_job(server, root)
    page = data_of(call(server, "get_statement_transactions", job_id=job, offset=2, limit=2))
    assert (page["total"], page["offset"], page["limit"]) == (6, 2, 2)
    assert len(page["items"]) == 2
    assert page["has_more"] is True
    last = data_of(call(server, "get_statement_transactions", job_id=job, offset=4, limit=100))
    assert len(last["items"]) == 2
    assert last["has_more"] is False


@pytest.mark.req("REQ-18")
def test_transactions_filter_by_amount_and_text(server, root: Path):
    job = parsed_job(server, root)
    out = data_of(call(server, "get_statement_transactions", job_id=job, max_amount="0"))
    assert out["total"] == 3
    assert all(Decimal(t["amount"]) < 0 for t in out["items"])
    big = data_of(call(server, "get_statement_transactions", job_id=job, min_amount="50"))
    assert big["total"] == 3
    text = data_of(call(server, "get_statement_transactions", job_id=job, search_text="shop 3"))
    assert [t["description"] for t in text["items"]] == ["Shop 3"]


@pytest.mark.req("REQ-18")
def test_transactions_needs_review_only(tmp_path: Path):
    rows = txns(6)
    bad = rows[3]
    rows[3] = (*bad[:3], bad[3] + Decimal("5"))
    root = tmp_path / "root"
    root.mkdir()
    (root / "hb_export.csv").write_bytes(hb_csv(rows))
    server = create_server(as_service(make_service()), allowed_roots=[root], run_db=tmp_path / "runs.db")
    job = parsed_job(server, root)
    everything = data_of(call(server, "get_statement_transactions", job_id=job))
    flagged = [t for t in everything["items"] if t["balance_verified"] is not True]
    assert 0 < len(flagged) < everything["total"]
    out = data_of(call(server, "get_statement_transactions", job_id=job, needs_review_only=True))
    assert out["items"] == flagged
    assert out["total"] == len(flagged)
    none = data_of(call(server, "get_statement_transactions", job_id=job, needs_review_only=True, search_text="zzz"))
    assert none["total"] == 0
    paged = data_of(call(server, "get_statement_transactions", job_id=job, needs_review_only=True, limit=1))
    assert paged["total"] == len(flagged)
    assert len(paged["items"]) == 1


@pytest.mark.req("REQ-18")
def test_transactions_errors(server, root: Path):
    assert error_of(call(server, "get_statement_transactions", job_id="0" * 16))["code"] == "not_found"
    assert error_of(call(server, "get_statement_transactions", job_id="bad"))["code"] == "invalid_request"
    job = parsed_job(server, root)
    assert error_of(call(server, "get_statement_transactions", job_id=job, limit=0))["code"] == "invalid_request"
    assert (
        error_of(call(server, "get_statement_transactions", job_id=job, min_amount="abc"))["code"] == "invalid_request"
    )


@pytest.mark.req("REQ-18")
def test_validate_statement_csv(server, root: Path):
    text = (root / csv_name(root)).read_text(encoding="utf-8-sig")
    out = data_of(call(server, "validate_statement_csv", csv_text=text))
    assert out["rows"] == 6
    assert out["data_verified"] is True
    assert error_of(call(server, "validate_statement_csv", csv_text="  "))["code"] == "empty_file"


# ------------------------------------------------------------------ resources


@pytest.mark.req("REQ-18")
def test_banks_resource(server):
    banks = read(server, "ocr-reader://banks")
    assert banks["banks"]
    first = banks["banks"][0]
    assert {"name", "country", "bic", "headers"} <= set(first)


@pytest.mark.req("REQ-18")
def test_run_resources(server, root: Path):
    out = data_of(call(server, "parse_statement", file_path=str(root / csv_name(root)), preview_rows=0))
    recent = read(server, "ocr-reader://runs/recent")
    assert recent["runs"][0]["run_id"] == out["run_id"]
    assert recent["runs"][0]["job_id"] == out["job_id"]
    assert "straight_through_rate" in recent
    by_run = read(server, f"ocr-reader://runs/{out['run_id']}/metadata")
    assert by_run["run_id"] == out["run_id"]
    assert by_run["interface"] == "mcp"
    by_job = read(server, f"ocr-reader://jobs/{out['job_id']}/metadata")
    assert by_job["run_id"] == out["run_id"]


@pytest.mark.req("REQ-18")
def test_run_resources_without_a_run_store(svc: Probe):
    srv = create_server(as_service(svc), allowed_roots=[])
    assert read(srv, "ocr-reader://runs/recent")["runs"] == []
    assert read(srv, "ocr-reader://runs/nope/metadata")["error"]["code"] == "not_found"


# ------------------------------------------------------------------ transports and lifecycle


@pytest.mark.req("REQ-18")
def test_server_settings_for_http(svc: Probe):
    srv = create_server(as_service(svc), allowed_roots=[], host="127.0.0.1", port=8091)
    assert (srv.settings.host, srv.settings.port, srv.settings.streamable_http_path) == ("127.0.0.1", 8091, "/mcp")


@pytest.mark.req("REQ-18")
def test_run_server_picks_transport(svc: Probe, monkeypatch: pytest.MonkeyPatch):
    calls: list[str] = []
    srv = create_server(as_service(svc), allowed_roots=[])
    monkeypatch.setattr(srv, "run", lambda transport="stdio", **_: calls.append(transport))
    run_server(srv, "stdio")
    run_server(srv, "streamable-http")
    assert calls == ["stdio", "streamable-http"]
    with pytest.raises(ValueError, match="transport"):
        run_server(srv, "sse")


@pytest.mark.req("REQ-18")
def test_lifespan_builds_and_closes_the_service_once():
    built: list[Probe] = []

    def factory() -> Probe:
        built.append(make_service())
        return built[-1]

    srv = create_server(service_factory=lambda: as_service(factory()), allowed_roots=[])
    assert built == []
    data = csv_file()[1]
    b64 = base64.b64encode(data).decode()
    data_of(call(srv, "inspect_statement", content_base64=b64, filename="a.csv"))
    assert len(built) == 1
    with pytest.raises(Exception, match="closed"):
        built[0].inspect(b"a,b\n1,2\n", "x.csv")


# ------------------------------------------------------------------ CLI commands


@pytest.mark.req("REQ-18")
def test_serve_mcp_wires_options(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    seen: dict[str, Any] = {}

    def fake_run(srv: Any, transport: str) -> None:
        seen["transport"], seen["port"], seen["host"] = transport, srv.settings.port, srv.settings.host

    monkeypatch.setattr("adapters.mcp.core.run_server", fake_run)
    res = CliRunner().invoke(
        cli_app,
        [
            "serve-mcp",
            "--transport",
            "streamable-http",
            "--host",
            "127.0.0.1",
            "--port",
            "8090",
            "--root",
            str(tmp_path),
        ],
    )
    assert res.exit_code == 0, res.output
    assert seen == {"transport": "streamable-http", "port": 8090, "host": "127.0.0.1"}


@pytest.mark.req("REQ-18")
def test_serve_mcp_refuses_non_loopback_host(tmp_path: Path):
    res = CliRunner().invoke(cli_app, ["serve-mcp", "--transport", "streamable-http", "--host", "0.0.0.0"])  # noqa: S104
    assert res.exit_code != 0


@pytest.mark.req("REQ-18")
def test_serve_api_launches_uvicorn_factory(monkeypatch: pytest.MonkeyPatch):
    pytest.importorskip("uvicorn")
    import uvicorn

    seen: dict[str, Any] = {}
    monkeypatch.setattr(uvicorn, "run", lambda target, **kw: seen.update(target=target, **kw))
    res = CliRunner().invoke(cli_app, ["serve-api", "--port", "8123"])
    assert res.exit_code == 0, res.output
    assert seen["target"] == "adapters.api.app:app_from_env"
    assert seen["factory"] is True
    assert (seen["host"], seen["port"]) == ("127.0.0.1", 8123)


@pytest.mark.req("REQ-18")
@pytest.mark.parametrize(("command", "module", "extra"), [("serve-api", "uvicorn", "api"), ("serve-mcp", "mcp", "mcp")])
def test_serve_commands_explain_missing_extra(monkeypatch: pytest.MonkeyPatch, command: str, module: str, extra: str):
    for name in [m for m in sys.modules if m == module or m.startswith(module + ".")]:
        monkeypatch.setitem(sys.modules, name, None)
    res = CliRunner().invoke(cli_app, [command])
    assert res.exit_code == 2
    assert f"ocr-reader[{extra}]" in res.output


# ------------------------------------------------------------------ architecture


@pytest.mark.req("REQ-18")
def test_mcp_adapter_does_not_import_other_driving_adapters():
    bad: list[str] = []
    for path in MCP_DIR.glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else []
            if isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module]
            bad += [f"{path.name}: {n}" for n in names if n.startswith(("adapters.api", "adapters.cli"))]
    assert bad == []
    assert all(len(p.read_text().splitlines()) <= 350 for p in MCP_DIR.glob("*.py"))


@pytest.mark.req("REQ-18")
def test_cancelled_mcp_call_cancels_a_running_job(svc: Probe, root: Path, server: Any):
    import threading

    saw_cancel, started = threading.Event(), threading.Event()

    def polling_parse(request: ParseRequest, **kw: Any) -> ParseResult:
        started.set()
        for _ in range(100):
            if kw["cancel"].cancelled:
                saw_cancel.set()
                break
            threading.Event().wait(0.05)
        raise RuntimeError("stopped")

    svc.parse = polling_parse  # type: ignore[method-assign]

    async def go() -> None:
        import anyio  # the MCP server cancels a call with an anyio scope, which a thread shield holds back

        async with anyio.create_task_group() as tg:
            tg.start_soon(lambda: server.call_tool("parse_statement", {"file_path": csv_name(root)}))
            assert await anyio.to_thread.run_sync(started.wait, 3)
            tg.cancel_scope.cancel()

    run_async(go())
    assert saw_cancel.wait(3)


# ------------------------------------------------------------------ No filesystem paths in outputs


@pytest.mark.req("REQ-18")
def test_no_recipe_folder_path_in_mcp_outputs(tmp_path: Path, root: Path):
    from adapters.recipes import FsRecipeStore

    recipes = tmp_path / "recipes"
    svc = make_service(tmp_path / "runs.db")
    svc.recipes = FsRecipeStore(recipes, include_builtin=False)  # type: ignore[assignment]
    srv = create_server(as_service(svc), allowed_roots=[root], run_db=tmp_path / "runs.db")
    path = str(root / csv_name(root))
    parsed = data_of(call(srv, "parse_statement", file_path=path))
    assert any(recipes.rglob("*")), "the run must have saved a recipe, or this test proves nothing"
    outs = [
        parsed,
        data_of(call(srv, "inspect_statement", file_path=path)),
        data_of(call(srv, "get_statement_transactions", job_id=parsed["job_id"])),
        read(srv, "ocr-reader://runs/recent"),
        read(srv, f"ocr-reader://runs/{parsed['run_id']}/metadata"),
        read(srv, f"ocr-reader://jobs/{parsed['job_id']}/metadata"),
    ]
    for out in outs:
        text = json.dumps(out)
        assert str(tmp_path) not in text
        assert '"location"' not in text


@pytest.mark.req("REQ-18")
def test_tool_calls_share_one_capacity_limiter(svc: Probe):
    import threading

    live, peak, lock = 0, 0, threading.Lock()
    real = svc.validate_csv

    def slow_validate(text: str, **kw: Any) -> Any:
        nonlocal live, peak
        with lock:
            live += 1
            peak = max(peak, live)
        threading.Event().wait(0.2)
        with lock:
            live -= 1
        return real(text, **kw)

    svc.validate_csv = slow_validate  # type: ignore[method-assign]
    srv = create_server(as_service(svc), allowed_roots=[], max_concurrent_jobs=1)

    async def go() -> None:
        async with create_connected_server_and_client_session(srv._mcp_server) as client:
            await asyncio.gather(*(client.call_tool("validate_statement_csv", {"csv_text": "x"}) for _ in range(3)))

    run_async(go())
    assert peak == 1
