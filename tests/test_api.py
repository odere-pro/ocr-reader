"""The FastAPI adapter: endpoints, error to HTTP mapping, upload limit, lifespan, no paths in bodies."""

from __future__ import annotations

import ast
import json
from collections.abc import MutableMapping
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any, cast

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("multipart")

from fastapi.testclient import TestClient

from adapters.api.app import create_app
from adapters.api.routes import Service
from adapters.banks.toml_registry import TomlBankRegistry
from adapters.readers import FileReader
from adapters.recipes import MemoryRecipeStore
from adapters.store.memory import MemoryArtifactStore
from application.pipeline import ParseStatementService
from application.ports import ParseRequest, ParseResult
from application.settings import EngineSettings
from domain.errors import ERROR_SPECS

API = Path(__file__).parents[1] / "src" / "adapters" / "api"


class LocalClient(TestClient):
    """TestClient on a loopback Host (the API rejects ``testserver``)."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        kwargs.setdefault("base_url", "http://localhost")
        super().__init__(*args, **kwargs)


def csv_file() -> tuple[str, bytes]:
    """A six-row Handelsbanken-style export (decimal comma, running balance)."""
    balance, lines = Decimal("1000.00"), ["Reskontradatum;Transaktionsdatum;Text;Belopp;Saldo;Meddelande"]
    for i in range(6):
        amount = Decimal("-12.50") if i % 2 else Decimal("100.00")
        balance += amount
        d = date(2026, 9, 1 + i)
        lines.append(f"{d};{d};Shop {i};{amount};{balance};".replace(".", ","))
    return "hb_export.csv", ("\n".join(lines) + "\n").encode()


class RunsStub:
    def __init__(self) -> None:
        self.runs: dict[str, dict[str, Any]] = {}

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        return self.runs.get(run_id)


class Probe(ParseStatementService):
    """Real service that records what the API passed in, and can turn results into failed runs."""

    seen: list[ParseRequest]
    fail_with: str | None = None
    fail_message = "x"
    closed_count = 0

    def parse(self, request: ParseRequest, **kw: Any) -> ParseResult:
        self.seen.append(request)
        result = super().parse(request, **kw)
        if self.fail_with:
            failed = {"status": "failed", "error_code": self.fail_with, "error": self.fail_message}
            meta = result.metadata.model_copy(update=failed)
            result = ParseResult(job_id=result.job_id, report=result.report, metadata=meta, csv="", artifacts={})
        return result

    def close(self) -> None:
        type(self).closed_count += 1
        super().close()


def as_service(svc: Probe) -> Service:
    """``Service`` is a nominal class over the five ports; ``Probe`` implements all of them."""
    return cast(Service, svc)


def make_service(runs: RunsStub | None = None, checks: tuple[Any, ...] = ()) -> Probe:
    svc = Probe(
        reader=FileReader(dpi=72),
        store=MemoryArtifactStore(),
        banks=TomlBankRegistry(),
        ocr=None,
        llm=None,
        recipes=MemoryRecipeStore(),
        runs=runs,
        settings=EngineSettings(model="vis"),
        checks=checks,
    )
    svc.seen = []
    return svc


@pytest.fixture
def svc() -> Probe:
    return make_service(RunsStub())


@pytest.fixture
def client(svc: Probe):
    with LocalClient(create_app(service_factory=lambda: as_service(svc))) as c:
        yield c


def upload(name: str, data: bytes, mime: str = "application/octet-stream") -> dict[str, Any]:
    return {"files": {"file": (name, data, mime)}}


# ------------------------------------------------------------------ health and lifespan


@pytest.mark.req("REQ-17")
def test_health_live(client):
    r = client.get("/health/live")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


class StubCheck:
    def __init__(self, name: str, error: str | None = None) -> None:
        self.name, self.error = name, error

    def check(self) -> str:
        if self.error:
            raise RuntimeError(self.error)
        return f"{self.name} fine"


@pytest.mark.req("REQ-17")
def test_health_ready_is_200_when_every_check_passes():
    svc = make_service(checks=(StubCheck("run_db"), StubCheck("model_server")))
    with LocalClient(create_app(service_factory=lambda: as_service(svc))) as c:
        r = c.get("/health/ready")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ready"
    assert body["failing"] == []
    assert [(x["name"], x["ok"], x["detail"]) for x in body["checks"]] == [
        ("run_db", True, "run_db fine"),
        ("model_server", True, "model_server fine"),
    ]


@pytest.mark.req("REQ-17")
@pytest.mark.parametrize("bad", ["run_db", "model_server"])
def test_health_ready_is_503_listing_each_failing_check(bad):
    checks = tuple(StubCheck(n, "down" if n == bad else None) for n in ("run_db", "model_server"))
    svc = make_service(checks=checks)
    with LocalClient(create_app(service_factory=lambda: as_service(svc))) as c:
        r = c.get("/health/ready")
    assert r.status_code == 503
    body = r.json()
    assert body["status"] == "not_ready"
    assert body["failing"] == [bad]
    failed = next(x for x in body["checks"] if x["name"] == bad)
    assert failed["ok"] is False
    assert "down" in failed["detail"]


@pytest.mark.req("REQ-17")
def test_lifespan_builds_one_service_and_closes_it():
    built: list[Probe] = []

    def factory() -> Probe:
        built.append(make_service())
        return built[-1]

    app = create_app(service_factory=lambda: as_service(factory()))
    assert built == []  # nothing built at import / create time
    with LocalClient(app) as c:
        c.post("/v1/statements/inspect", **upload(*csv_file()))
        c.post("/v1/statements/inspect", **upload(*csv_file()))
        assert len(built) == 1
        assert app.state.service is built[0]
    with pytest.raises(Exception, match="closed"):
        built[0].inspect(b"a,b\n1,2\n", "x.csv")


# ------------------------------------------------------------------ inspect / parse


@pytest.mark.req("REQ-17")
def test_inspect_returns_file_facts_without_paths(client):
    name, data = csv_file()
    r = client.post("/v1/statements/inspect", **upload("../../etc/" + name, data, "text/csv"))
    assert r.status_code == 200
    body = r.json()
    assert body["file_type"] == "csv"
    assert body["size_bytes"] == len(data)
    assert body["header"]
    assert body["filename"] == name  # directory parts of the client's file name are dropped
    assert "/" not in r.text.replace("\\/", "/").replace("text/csv", "")


@pytest.mark.req("REQ-17")
def test_parse_json_carries_interface_trace_id_and_no_paths(client, svc):
    name, data = csv_file()
    r = client.post("/v1/statements/parse", headers={"X-Request-ID": "req-123"}, **upload(name, data))
    assert r.status_code == 200
    body = r.json()
    assert set(body) == {"job_id", "run_id", "status", "report", "metadata", "csv"}
    assert body["status"] == "ok"
    assert body["metadata"]["run_id"] == body["run_id"]
    assert body["metadata"]["interface"] == "api"
    assert body["metadata"]["trace_id"] == "req-123"
    assert len(body["report"]["transactions"]) == 6
    assert body["csv"].startswith("transaction_id,booking_date")
    assert "artifacts" not in body
    assert "raw/" not in r.text
    assert svc.seen[0].interface == "api"
    assert svc.seen[0].path is None


@pytest.mark.req("REQ-17")
def test_parse_traceparent_used_and_bad_trace_id_dropped(client, svc):
    name, data = csv_file()
    tp = "00-0af7651916cd43dd8448eb211c80319c-b7ad6b7169203331-01"
    client.post("/v1/statements/parse", headers={"traceparent": tp}, **upload(name, data))
    client.post("/v1/statements/parse", headers={"X-Request-ID": "has space"}, **upload(name, data))
    assert svc.seen[0].trace_id == tp
    assert svc.seen[1].trace_id is None


@pytest.mark.req("REQ-17")
def test_parse_form_options_reach_the_request(client, svc):
    name, data = csv_file()
    r = client.post(
        "/v1/statements/parse",
        data={"use_agents": "false", "wide": "true", "pages": "1-2", "timeout_s": "30", "dialects": ["handelsbanken"]},
        **upload(name, data),
    )
    assert r.status_code == 200
    o = svc.seen[0].options
    assert (o.use_agents, o.wide, o.pages, o.timeout_s, o.dialects) == (False, True, "1-2", 30.0, ["handelsbanken"])


@pytest.mark.req("REQ-17")
def test_parse_accept_csv_streams_csv_with_headers(client):
    name, data = csv_file()
    r = client.post("/v1/statements/parse", headers={"Accept": "text/csv"}, **upload(name, data))
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/csv")
    assert r.text.startswith("transaction_id,booking_date")
    assert len(r.headers["x-ocr-reader-run-id"]) == 16
    assert r.headers["x-ocr-reader-straight-through"] in ("true", "false")


@pytest.mark.req("REQ-17")
def test_missing_file_is_a_400_problem(client):
    r = client.post("/v1/statements/parse")
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "invalid_request"


# ------------------------------------------------------------------ error mapping


@pytest.mark.req("REQ-17")
@pytest.mark.parametrize(
    ("name", "data", "code"),
    [("a.csv", b"", "empty_file"), ("a.bin", b"\x00\x01\x02binary", "unsupported_file")],
)
def test_reader_errors_map_to_status(client, name, data, code):
    for url in ("/v1/statements/inspect", "/v1/statements/parse"):
        r = client.post(url, **upload(name, data))
        assert r.status_code == ERROR_SPECS[code].http_status, url
        body = r.json()
        assert (body["problem"] if "problem" in body else body["error"])["code"] == code, url
        assert body["run_id"] if url.endswith("parse") else True


@pytest.mark.req("REQ-17")
@pytest.mark.parametrize(
    "code", ["no_table_found", "mapping_failed", "ocr_failed", "model_unavailable", "timeout", "model_error"]
)
def test_failed_run_maps_status_and_returns_full_metadata(svc, code):
    svc.fail_with = code
    name, data = csv_file()
    with LocalClient(create_app(service_factory=lambda: as_service(svc))) as c:
        r = c.post("/v1/statements/parse", **upload(name, data))
        spec = ERROR_SPECS[code]
        assert r.status_code == spec.http_status
        body = r.json()
        assert body["error_code"] == code
        assert body["run_id"]
        assert body["input"]["filename"] == name
        assert body["problem"]["code"] == code
        assert r.headers.get("retry-after") == (str(spec.retry_after_s) if spec.retry_after_s else None)
        csv_r = c.post("/v1/statements/parse", headers={"Accept": "text/csv"}, **upload(name, data))
        assert csv_r.status_code == spec.http_status


@pytest.mark.req("REQ-17")
def test_internal_errors_are_500_problems(svc):
    def boom(*a: Any, **k: Any):
        raise RuntimeError("secret /Users/me/x")

    svc.inspect = boom  # type: ignore[method-assign]
    with LocalClient(create_app(service_factory=lambda: as_service(svc)), raise_server_exceptions=False) as c:
        r = c.post("/v1/statements/inspect", **upload(*csv_file()))
    assert r.status_code == 500
    assert r.json()["error"]["code"] == "internal"
    assert "secret" not in r.text  # no internals leak


# ------------------------------------------------------------------ upload size limit


@pytest.mark.req("REQ-06")
def test_upload_over_limit_is_413(svc):
    with LocalClient(create_app(service_factory=lambda: as_service(svc), max_upload_bytes=1000)) as c:
        r = c.post("/v1/statements/parse", **upload("big.csv", b"a,b\n" + b"1,2\n" * 1000))
        assert r.status_code == 413
        assert r.json()["error"]["code"] == "file_too_large"
        small = c.post("/v1/statements/inspect", **upload("ok.csv", b"a,b\n1,2\n"))
        assert small.status_code == 200
    assert svc.seen == []


@pytest.mark.req("REQ-06")
def test_chunked_upload_over_limit_stops_early_with_413(svc):
    """No Content-Length: the app must stop reading soon after the limit, not spool the whole body."""
    import asyncio

    limit, chunk, total_chunks = 1000, 64 * 1024, 320  # 20 MiB offered
    boundary = "b"
    head = f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="big.csv"\r\n\r\n'.encode()
    state: dict[str, Any] = {"reads": 0, "sent": []}

    async def receive() -> dict[str, Any]:
        i = state["reads"]
        state["reads"] += 1
        if i >= total_chunks:
            return {"type": "http.request", "body": b"", "more_body": False}
        body = head + b"x" * chunk if i == 0 else b"x" * chunk
        return {"type": "http.request", "body": body, "more_body": True}

    async def send(message: MutableMapping[str, Any]) -> None:
        state["sent"].append(message)

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": "/v1/statements/inspect",
        "raw_path": b"/v1/statements/inspect",
        "query_string": b"",
        "root_path": "",
        "headers": [(b"host", b"localhost"), (b"content-type", f"multipart/form-data; boundary={boundary}".encode())],
        "client": ("test", 1),
        "server": ("test", 80),
        "state": {},
    }
    app = create_app(service_factory=lambda: as_service(svc), max_upload_bytes=limit)
    asyncio.run(app(scope, receive, send))
    start = next(m for m in state["sent"] if m["type"] == "http.response.start")
    assert start["status"] == 413
    assert state["reads"] < 5, f"read {state['reads']} chunks of {total_chunks}"


@pytest.mark.req("REQ-06")
def test_validate_body_over_limit_is_413(svc):
    with LocalClient(create_app(service_factory=lambda: as_service(svc), max_upload_bytes=100)) as c:
        r = c.post("/v1/statements/validate", content=b"x" * 500, headers={"Content-Type": "text/csv"})
    assert r.status_code == 413


# ------------------------------------------------------------------ validate / jobs / runs


def standard_csv_text(client) -> str:
    name, data = csv_file()
    return client.post("/v1/statements/parse", **upload(name, data)).json()["csv"]


@pytest.mark.req("REQ-17")
def test_validate_json_and_raw_csv(client):
    text = standard_csv_text(client)
    r = client.post("/v1/statements/validate", json={"csv": text})
    assert r.status_code == 200
    q = r.json()
    assert q["rows"] == 6
    assert q["balance_check"]["breaks"] == 0
    assert "data_verified" in q
    raw = client.post("/v1/statements/validate", content=text.encode(), headers={"Content-Type": "text/csv"})
    assert raw.status_code == 200
    assert raw.json()["rows"] == 6


@pytest.mark.req("REQ-17")
def test_validate_reports_balance_breaks(client):
    lines = standard_csv_text(client).splitlines()
    head = lines[0].split(",")
    i = head.index("balance")  # break the chain in one row
    row = lines[3].split(",")
    row[i] = "9999.99"
    lines[3] = ",".join(row)
    r = client.post("/v1/statements/validate", json={"csv": "\n".join(lines) + "\n"})
    assert r.status_code == 200
    assert r.json()["balance_check"]["breaks"] > 0


def job_items(client) -> list[dict]:
    name, data = csv_file()
    job = client.post("/v1/statements/parse", **upload(name, data)).json()["job_id"]
    return client.get(f"/v1/jobs/{job}/transactions", params={"limit": 500}).json()["items"]


@pytest.mark.req("REQ-17")
def test_validate_job_items_match_its_csv(client):
    items = job_items(client)
    expected = client.post("/v1/statements/validate", json={"csv": standard_csv_text(client)})
    assert expected.status_code == 200
    for body in ({"transactions": items}, items):
        r = client.post("/v1/statements/validate", json=body)
        assert r.status_code == 200, r.text
        assert r.json() == expected.json()


@pytest.mark.req("REQ-17")
def test_validate_transactions_options_and_bad_items(client):
    items = job_items(client)
    ok = client.post("/v1/statements/validate", json={"transactions": items, "default_currency": "SEK"})
    assert ok.status_code == 200
    assert client.post("/v1/statements/validate", json={"transactions": [{"nope": 1}]}).status_code == 400
    assert client.post("/v1/statements/validate", json=[]).status_code == 400
    assert client.post("/v1/statements/validate", json={"csv": "a", "transactions": items}).status_code == 400


@pytest.mark.req("REQ-17")
def test_validate_empty_is_400(client):
    r = client.post("/v1/statements/validate", json={"csv": ""})
    assert r.status_code == 400


@pytest.mark.req("REQ-17")
def test_job_transactions_are_paginated(client):
    name, data = csv_file()
    job = client.post("/v1/statements/parse", **upload(name, data)).json()["job_id"]
    r = client.get(f"/v1/jobs/{job}/transactions", params={"offset": 2, "limit": 3})
    assert r.status_code == 200
    page = r.json()
    assert (page["job_id"], page["offset"], page["limit"], page["total"]) == (job, 2, 3, 6)
    assert len(page["items"]) == 3
    assert client.get(f"/v1/jobs/{'0' * 16}/transactions").status_code == 404
    assert client.get(f"/v1/jobs/{job}/transactions", params={"limit": 0}).status_code == 400
    assert client.get(f"/v1/jobs/{job}/transactions", params={"offset": -1}).status_code == 400
    assert client.get("/v1/jobs/not-an-id/transactions").status_code == 400


@pytest.mark.req("REQ-17")
def test_run_metadata_lookup(svc):
    svc.runs.runs["abc"] = {"run_id": "abc", "agent_actions": []}  # type: ignore[union-attr]
    with LocalClient(create_app(service_factory=lambda: as_service(svc))) as c:
        r = c.get("/v1/runs/abc")
        assert r.status_code == 200
        assert r.json() == {"run_id": "abc", "agent_actions": []}
        miss = c.get("/v1/runs/nope")
        assert miss.status_code == 404
        assert miss.json()["error"]["code"] == "not_found"


# ------------------------------------------------------------------ structure


@pytest.mark.req("REQ-28")
def test_api_adapter_is_independent_and_small():
    bad = []
    for f in API.glob("*.py"):
        assert len(f.read_text().splitlines()) <= 350, f.name
        for node in ast.walk(ast.parse(f.read_text())):
            mods = [a.name for a in node.names] if isinstance(node, ast.Import) else []
            if isinstance(node, ast.ImportFrom) and node.module:
                mods.append(node.module)
            bad += [f"{f.name}: {m}" for m in mods if m.startswith(("adapters.cli", "adapters.mcp"))]
    assert bad == []


@pytest.mark.req("REQ-17")
def test_dtos_have_no_path_fields():
    from adapters.api import schemas

    text = json.dumps([m.model_json_schema() for m in (schemas.ParseResponse, schemas.ValidateBody)])
    assert '"path"' not in text
    assert "Path" not in text


@pytest.mark.req("REQ-17")
def test_no_recipe_folder_path_in_parse_failed_run_or_runs_bodies(tmp_path):
    from adapters.recipes import FsRecipeStore

    root = tmp_path / "recipes"
    svc = make_service(RunsStub())
    svc.recipes = FsRecipeStore(root, include_builtin=False)  # type: ignore[assignment]
    name, data = csv_file()
    with LocalClient(create_app(service_factory=lambda: as_service(svc))) as c:
        ok = c.post("/v1/statements/parse", **upload(name, data))
        assert ok.status_code == 200
        assert any(root.rglob("*")), "the run must have saved a recipe, or this test proves nothing"
        run_id = ok.json()["run_id"]
        stored = ok.json()["metadata"]
        svc.runs.runs[run_id] = {**stored, "run_id": run_id, "recipe": {**stored["recipe"], "location": str(root)}}  # type: ignore[union-attr]
        svc.fail_with = "mapping_failed"
        failed = c.post("/v1/statements/parse", **upload(name, data))
        runs = c.get(f"/v1/runs/{run_id}")
    for r in (ok, failed, runs):
        assert str(tmp_path) not in r.text
        assert "location" not in r.json().get("metadata", r.json()).get("recipe", {})


# ------------------------------------------------------------------ Cancel on disconnect, one file


@pytest.mark.req("REQ-22")
def test_disconnect_cancels_a_running_job(svc: Probe):
    import asyncio
    import threading

    started, saw_cancel = threading.Event(), threading.Event()

    def polling_parse(request: ParseRequest, **kw: Any) -> ParseResult:
        started.set()
        for _ in range(100):
            if kw["cancel"].cancelled:
                saw_cancel.set()
                break
            threading.Event().wait(0.05)
        raise RuntimeError("stopped")

    svc.parse = polling_parse  # type: ignore[method-assign]
    name, data = csv_file()
    boundary = "bnd"
    body = (
        (
            f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{name}"\r\n'
            f"Content-Type: text/csv\r\n\r\n"
        ).encode()
        + data
        + f"\r\n--{boundary}--\r\n".encode()
    )
    scope = {
        "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "POST",
        "path": "/v1/statements/parse", "raw_path": b"/v1/statements/parse", "query_string": b"", "root_path": "",
        "scheme": "http", "server": ("t", 80), "client": ("c", 1), "state": {},
        "headers": [
            (b"host", b"localhost"),
            (b"content-type", f"multipart/form-data; boundary={boundary}".encode()),
            (b"content-length", str(len(body)).encode()),
        ],
    }  # fmt: skip

    async def go() -> None:
        sent = False

        async def receive() -> dict[str, Any]:
            nonlocal sent
            if not sent:
                sent = True
                return {"type": "http.request", "body": body, "more_body": False}
            if not started.is_set():  # is_disconnected() polls with a zero timeout: never block here
                await asyncio.sleep(10)  # lint-tests: ok a client that stays connected until the test ends
            return {"type": "http.disconnect"}

        async def send(message: MutableMapping[str, Any]) -> None:
            pass

        await asyncio.wait_for(app(scope, receive, send), 5)

    with LocalClient(create_app(service_factory=lambda: as_service(svc))) as c:
        app = c.app
        asyncio.run(go())
    assert saw_cancel.wait(3)


@pytest.mark.req("REQ-17")
def test_two_files_in_one_upload_are_rejected_with_4xx(client):
    name, data = csv_file()
    r = client.post("/v1/statements/parse", files=[("file", (name, data)), ("file", (name, data))])
    assert 400 <= r.status_code < 500
    r = client.post("/v1/statements/parse", files=[("file", (name, data)), ("other", (name, data))])
    assert 400 <= r.status_code < 500


@pytest.mark.req("REQ-22")
def test_service_calls_share_one_capacity_limiter_and_health_stays_off_it(svc: Probe):
    import threading

    first_in, release, second_in = threading.Event(), threading.Event(), threading.Event()
    calls: list[int] = []
    real_parse = svc.parse

    def blocking_parse(request: ParseRequest, **kw: Any) -> ParseResult:
        calls.append(1)
        if len(calls) == 1:
            first_in.set()
            release.wait(5)
        else:
            second_in.set()
        return real_parse(request, **kw)

    svc.parse = blocking_parse  # type: ignore[method-assign]
    name, data = csv_file()
    results: list[int] = []
    with LocalClient(create_app(service_factory=lambda: as_service(svc), max_concurrent_jobs=1)) as c:

        def post() -> None:
            results.append(c.post("/v1/statements/parse", files={"file": (name, data, "text/csv")}).status_code)

        threads = [threading.Thread(target=post) for _ in range(2)]
        threads[0].start()
        assert first_in.wait(5)
        threads[1].start()
        assert not second_in.wait(0.5)  # the second parse waits for the single slot
        assert c.get("/health/live").status_code == 200  # health answers meanwhile
        release.set()
        for t in threads:
            t.join(10)
    assert second_in.is_set()
    assert results == [200, 200]
