from __future__ import annotations

import asyncio
import http.client
import json
import logging
import os
import signal
import socket
import sqlite3
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from adapters.api.app import create_app
from adapters.container import edge, health, run
from adapters.dashboard import Dashboard, serve
from adapters.mcp.core import create_server
from adapters.store.capped import CappedArtifactStore
from adapters.telemetry.logs import EventLogHandler, safe_message
from adapters.telemetry.private import without_content
from adapters.telemetry.sqlite import SqliteRunStore
from application.ports import ParseOptions, ParseRequest
from domain.kernel.report import ProcessMetadata
from tests.waiting import wait_until
from wiring import ReaderConfig, build_service, build_worker_service

ROOT = Path(__file__).resolve().parents[4]
CANARY = "KANARIEFAGEL9876543210"
BROKEN = (
    f"Kontonummer;{CANARY[-10:]}\n\nReskontradatum;Transaktionsdatum;Text;Belopp;Saldo\n"
    f"2026-01-02;2026-01-02;{CANARY};-1,00;9,00\n2026-01-03;2026-01-03;{CANARY};-1,00;7777,00\n"
    "2026-01-04;2026-01-04;C;-1,00;7,00\n"
).encode()


def config(tmp_path: Path) -> ReaderConfig:
    return ReaderConfig(
        provider="none",
        content_free_log=True,
        learn_recipes=False,
        keep_files="never",
        out_dir=tmp_path / "jobs",
        recipes_dir=tmp_path / "recipes",
        run_db=tmp_path / "data" / "ocr-reader.db",
    )


def client(tmp_path: Path) -> TestClient:
    return TestClient(create_app(config=config(tmp_path)), base_url="http://127.0.0.1:8000")


def database_bytes(tmp_path: Path) -> bytes:
    return b"".join(p.read_bytes() for p in (tmp_path / "data").iterdir())


@pytest.mark.req("REQ-24")
@pytest.mark.parametrize("data", [BROKEN, b"%PDF-1.7 " + CANARY.encode()], ids=["needs_review", "failed"])
def test_no_document_content_reaches_the_database(data: bytes, tmp_path: Path):
    with client(tmp_path) as c:
        reply = c.post("/v1/statements/parse", files={"file": (f"{CANARY}.csv", data)})
        assert reply.status_code in (200, 415)
        stored = database_bytes(tmp_path)

    stored += database_bytes(tmp_path)
    assert CANARY.encode() not in stored
    assert CANARY[-10:].encode() not in stored
    assert b"7777" not in stored
    with sqlite3.connect(tmp_path / "data" / "ocr-reader.db") as db:
        assert db.execute("SELECT COUNT(*) FROM runs").fetchone() == (1,)


@pytest.mark.req("REQ-24")
def test_review_reasons_are_gate_names_only(tmp_path: Path):
    with build_service(config(tmp_path)) as service:
        result = service.parse(
            ParseRequest(data=BROKEN, filename="a.csv", options=ParseOptions(use_agents=False), interface="api")
        )
    meta = without_content(result.metadata.model_dump(mode="json"))

    assert result.metadata.status == "needs_review"
    assert "balance_chain" in meta["quality"]["review_reasons"]
    assert CANARY not in json.dumps(meta)
    assert not any("detail" in g for g in meta["quality"]["gates"])


@pytest.mark.req("REQ-24")
def test_a_new_metadata_field_stays_out_until_it_is_named():
    assert "surprise" not in without_content({"surprise": CANARY, "quality": {"surprise": CANARY}})["quality"]


@pytest.mark.req("REQ-20")
def test_a_container_run_leaves_no_files_beside_the_jobs(tmp_path: Path):
    with client(tmp_path) as c:
        c.post("/v1/statements/parse", files={"file": ("a.csv", BROKEN)})

    names = {p.name for p in (tmp_path / "jobs").rglob("*") if p.is_file()}
    assert names == {"parsed.csv", "report.json", "metadata.json"}


@pytest.mark.req("REQ-20")
def test_only_the_newest_jobs_stay(tmp_path: Path):
    store = CappedArtifactStore(tmp_path, max_jobs=2)
    for n, job in enumerate(("a", "b", "c")):
        store.save_text(job, "report.json", "{}")
        os.utime(tmp_path / job, (n, n))

    assert sorted(p.name for p in tmp_path.iterdir()) == ["b", "c"]


def record(name: str, msg: object, args: tuple = (), exc: BaseException | None = None) -> logging.LogRecord:
    info = (type(exc), exc, None) if exc else None
    return logging.LogRecord(name, logging.WARNING, "x.py", 1, msg, args, info)  # type: ignore[arg-type]


@pytest.mark.req("REQ-24")
@pytest.mark.parametrize(
    ("rec", "expected"),
    [
        (record("any", "bad cell %s", (CANARY,)), "bad cell %s"),
        (record("any", "boom", exc=ValueError(CANARY)), "boom [ValueError]"),
        (record("any", ValueError(CANARY)), "ValueError"),
        (
            record("uvicorn.access", '%s - "%s %s HTTP/%s" %d', ("1.2.3.4:5", "GET", f"/x?q={CANARY}", "1.1", 200)),
            "GET /x 200",
        ),
    ],
    ids=["template", "crash", "object", "access"],
)
def test_a_log_line_never_holds_its_arguments(rec: logging.LogRecord, expected: str):
    assert safe_message(rec) == expected


@pytest.mark.req("REQ-26")
def test_server_logs_show_on_the_dashboard_with_a_level_filter(tmp_path: Path):
    store = SqliteRunStore(tmp_path / "x.db")
    handler = EventLogHandler(store)
    handler.handle(record("uvicorn.error", "<b>started</b>"))
    dash = Dashboard(tmp_path / "x.db")

    def shown(level: str | None) -> list[str]:
        return [event["event"] for event in json.loads(dash.logs(level))["events"]]

    assert "<b>started</b>" in json.loads(dash.logs(None))["events"][0]["fields"]
    assert shown("warning") == shown("no such level") == ["log.uvicorn.error"]
    assert shown("error") == []


@pytest.mark.req("REQ-20")
def test_a_log_line_that_cannot_be_stored_breaks_nothing(capsys: pytest.CaptureFixture[str]):
    class Full:
        def emit(self, event: str, **fields: object) -> None:
            raise sqlite3.OperationalError(CANARY)

    EventLogHandler(Full()).handle(record("any", "text"))

    assert capsys.readouterr().err == "log line not stored\n"


def worker_metadata() -> ProcessMetadata:
    return (
        build_worker_service()
        .parse(ParseRequest(data=BROKEN, filename="a.csv", options=ParseOptions(use_agents=False), interface="worker"))
        .metadata
    )


def entry_points(tmp_path: Path) -> list[tuple[str, int]]:
    dash = Dashboard(tmp_path / "data" / "ocr-reader.db")
    tables = {t["title"]: t["table"] for t in json.loads(dash.metric_tables())["tables"]}
    return [(row[0], row[1]) for row in tables["Entry points"]["rows"]]


@pytest.mark.req("REQ-26")
def test_a_worker_run_shows_on_the_dashboard_once(tmp_path: Path):
    body = worker_metadata().model_dump_json()
    with client(tmp_path) as c:
        first, second = (c.post("/v1/runs", content=body) for _ in range(2))

    assert (first.status_code, first.json()["stored"]) == (201, True)
    assert (second.status_code, second.json()["stored"]) == (200, False)
    assert entry_points(tmp_path) == [("worker", 1)]
    assert CANARY.encode() not in database_bytes(tmp_path)


@pytest.mark.req("REQ-24")
@pytest.mark.parametrize(
    "change", [{"interface": "api"}, {"surprise": 1}, {"run_id": None}], ids=["other", "unknown_field", "no_id"]
)
def test_other_run_records_are_refused(change: dict, tmp_path: Path):
    body = worker_metadata().model_dump(mode="json") | change
    with client(tmp_path) as c:
        assert c.post("/v1/runs", json=body).status_code == 400


@pytest.mark.req("REQ-24")
def test_a_host_run_is_taken_and_stripped(tmp_path: Path):
    meta = worker_metadata().model_copy(update={"interface": "cli"})
    meta.input.filename = f"{CANARY}.csv"
    with client(tmp_path) as c:
        assert c.post("/v1/runs", content=meta.model_dump_json()).status_code == 201

    assert entry_points(tmp_path) == [("cli", 1)]
    assert CANARY.encode() not in database_bytes(tmp_path)


@pytest.mark.req("REQ-24")
def test_a_run_record_cannot_smuggle_document_text(tmp_path: Path):
    meta = worker_metadata()
    meta.bank.name = f"Anna {CANARY}"
    meta.timings.stages = {f"SE35 {CANARY}": 1.0, "read": 0.1}
    meta.recipe.id = f"åäö {CANARY}"
    meta.quality.gates[0].name = f"{CANARY} 1234,50"
    meta.models.model = f"<{CANARY}>"
    with client(tmp_path) as c:
        assert c.post("/v1/runs", content=meta.model_dump_json()).status_code == 201

    assert CANARY.encode() not in database_bytes(tmp_path)
    assert "Anna" not in Dashboard(tmp_path / "data" / "ocr-reader.db").run(meta.run_id).decode()


@pytest.mark.req("REQ-20")
def test_a_run_record_never_replaces_a_run(tmp_path: Path):
    store = SqliteRunStore(tmp_path / "x.db")
    meta = worker_metadata().model_dump(mode="json")

    assert store.add_run(meta)
    assert not store.add_run(meta | {"status": "failed"})
    assert store._conn.execute("SELECT status FROM runs").fetchall()[0][0] == meta["status"]


@pytest.mark.req("REQ-20")
def test_a_known_run_leaves_the_database_free_for_other_writers(tmp_path: Path):
    first, other = SqliteRunStore(tmp_path / "x.db"), SqliteRunStore(tmp_path / "x.db")
    meta = worker_metadata().model_dump(mode="json")
    first.add_run(meta)
    first.add_run(meta)
    other._conn.execute("PRAGMA busy_timeout = 0")

    other.emit("any")
    assert other._conn.execute("SELECT count(*) FROM events WHERE event = 'any'").fetchone()[0] == 1


@pytest.mark.req("REQ-20")
def test_a_run_that_fails_half_way_is_undone(tmp_path: Path):
    first, other = SqliteRunStore(tmp_path / "x.db"), SqliteRunStore(tmp_path / "x.db")
    meta = worker_metadata().model_dump(mode="json")
    page = {"page": object(), "method": "sheet"}
    with pytest.raises(sqlite3.Error):
        first._write_run(meta | {"extraction": [page], "metadata_json": ""}, "REPLACE")
    other._conn.execute("PRAGMA busy_timeout = 0")

    other.emit("any")
    assert other._conn.execute("SELECT COUNT(*) FROM runs").fetchone()[0] == 0


@pytest.mark.req("REQ-20")
def test_a_full_run_database_takes_no_more_run_records(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr("adapters.telemetry.sqlite.MAX_ADDED_RUNS", 0)
    with client(tmp_path) as c:
        assert c.post("/v1/runs", content=worker_metadata().model_dump_json()).status_code == 500


@pytest.mark.req("REQ-20")
def test_an_oversized_run_record_is_refused(tmp_path: Path):
    with client(tmp_path) as c:
        assert c.post("/v1/runs", content=b" " * (1024 * 1024 + 1)).status_code == 413


@pytest.mark.req("REQ-26")
def test_script_in_a_run_record_is_not_stored(tmp_path: Path):
    evil = "<script>alert(1)</script>"
    meta = worker_metadata()
    meta.bank.name = evil
    with client(tmp_path) as c:
        c.post("/v1/runs", content=meta.model_dump_json())
    dash = Dashboard(tmp_path / "data" / "ocr-reader.db")

    assert all(
        evil not in p.decode()
        for p in (dash.overview(), dash.metric_tables(), dash.runs(None), dash.run(meta.run_id), dash.logs(None))
    )


@pytest.mark.req("REQ-20")
def test_the_api_is_ready_without_a_model_server(tmp_path: Path):
    with client(tmp_path) as c:
        ready = c.get("/health/ready")

    assert ready.status_code == 200
    assert [check["name"] for check in ready.json()["checks"]] == ["run_db"]


@pytest.mark.req("REQ-13")
def test_a_scan_is_model_unavailable(tmp_path: Path):
    scan = (ROOT / "tests" / "corpus" / "scan_150dpi.png").read_bytes()
    with client(tmp_path) as c:
        reply = c.post("/v1/statements/parse", files={"file": ("s.png", scan)})

    assert reply.json()["problem"]["code"] == "model_unavailable"


def request(port: int, path: str, host: str = "127.0.0.1") -> tuple[int, str]:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        conn.request("GET", path, headers={"Host": host})
        reply = conn.getresponse()
        return reply.status, reply.read().decode()
    finally:
        conn.close()


@pytest.mark.req("REQ-26")
@pytest.mark.parametrize("state", ["missing", "garbage", "locked_out"])
def test_a_database_that_cannot_be_read_gives_a_page_not_a_crash(state: str, tmp_path: Path):
    db = tmp_path / "x.db"
    if state == "garbage":
        db.write_bytes(b"not a database" * 100)
    folder = tmp_path / "file"
    folder.write_text("in the way")
    server = serve(db if state != "locked_out" else folder / "x.db", port=0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        port = server.server_address[1]
        if state == "missing":
            assert request(port, "/api/overview")[0] == request(port, "/health")[0] == 200
        else:
            assert request(port, "/api/overview")[0] == request(port, "/health")[0] == 503
            assert json.loads(request(port, "/api/overview")[1]) == {"status": "database not readable"}
        assert request(port, "/health", host="evil.example")[0] == 421
    finally:
        server.shutdown()
        server.server_close()


@pytest.mark.req("REQ-26")
def test_a_service_not_seen_lately_is_shown_as_failed(tmp_path: Path):
    store = SqliteRunStore(tmp_path / "x.db")
    store.service_seen("api", ok=True)
    store.service_seen("mcp", ok=True)
    store._conn.execute("UPDATE services SET seen = '2020-01-01T00:00:00+00:00' WHERE name = 'mcp'")
    store._conn.commit()
    dash = Dashboard(tmp_path / "x.db")

    services = json.loads(dash.overview())["services"]["rows"]
    assert {row[0]: row[1] for row in services} == {"api": "ok", "mcp": "failed"}


@pytest.mark.req("REQ-20")
def test_old_runs_and_events_are_pruned(tmp_path: Path):
    store = SqliteRunStore(tmp_path / "x.db")
    meta = worker_metadata().model_dump(mode="json")
    store.record_run(meta | {"run_id": "new"})
    store.record_run(meta | {"run_id": "old", "created": "2020-01-01T00:00:00+00:00"})
    store.emit("a.event")
    store._conn.execute("UPDATE events SET ts = '2020'")

    store.prune(30)

    assert store._conn.execute("SELECT run_id FROM runs").fetchall()[0][0] == "new"
    assert store._conn.execute("SELECT COUNT(*) FROM events").fetchone()[0] == 0


class _Store:
    def __init__(self) -> None:
        self.seen: list[bool] = []
        self.pruned = 0

    def service_seen(self, name: str, *, ok: bool, detail: str = "") -> None:
        self.seen.append(ok)

    def prune(self, days: int) -> None:
        self.pruned += 1


@pytest.mark.req("REQ-20")
def test_a_service_that_stays_broken_ends_itself():
    store, left = _Store(), []
    answers = iter([False, True, *[False] * 4, True])

    run.watch("api", store, check=lambda _: next(answers), leave=left.append, pause=lambda _: None)  # type: ignore[arg-type]

    assert store.seen == [False, True, False, False, False, False]
    assert left == [run.EXIT_UNHEALTHY]
    assert store.pruned == 1


@pytest.mark.req("REQ-20")
@pytest.mark.parametrize("argv", [[], ["nope"], ["api", "x"], ["health", "api", "x"]])
def test_wrong_arguments_are_a_usage_error(argv: list[str]):
    assert run.main(argv) == run.EXIT_USAGE


@pytest.mark.req("REQ-20")
def test_the_entry_point_refuses_to_run_outside_a_container(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv(run.CONTAINER_ENV, raising=False)

    assert run.main(["api"]) == run.EXIT_USAGE


@pytest.mark.req("REQ-20")
@pytest.mark.parametrize("service", ["api", "mcp", "dash", "worker", "nope"])
def test_a_service_that_does_not_answer_is_unhealthy(service: str, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(health, "PORTS", {"api": 1, "mcp": 1, "dash": 1})
    monkeypatch.delenv("OCR_READER_ALIVE_FILE", raising=False)

    assert not health.healthy(service)


@pytest.mark.req("REQ-20")
def test_health_without_a_name_asks_for_the_running_service(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv(run.WORK_DIR_ENV, str(tmp_path))
    asked: list[str] = []
    monkeypatch.setattr(run, "healthy", lambda name: not asked.append(name))
    assert run.main(["health"]) == 0
    (tmp_path / "service").write_text("mcp")
    assert run.main(["health"]) == 0

    assert asked == ["", "mcp"]


@pytest.mark.req("REQ-20")
def test_a_worker_is_healthy_while_its_file_is_fresh(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    alive = tmp_path / "alive"
    alive.touch()
    monkeypatch.setenv("OCR_READER_ALIVE_FILE", str(alive))
    assert health.healthy("worker")

    old = time.time() - 60
    os.utime(alive, (old, old))
    assert not health.healthy("worker")


@pytest.mark.req("REQ-20")
def test_mcp_keeps_its_host_check_on_every_bind():
    security = create_server(host="0.0.0.0").settings.transport_security  # noqa: S104

    assert security is not None
    assert security.enable_dns_rebinding_protection
    assert all(h.startswith(("127.0.0.1", "localhost", "[::1]")) for h in security.allowed_hosts)


@pytest.mark.req("REQ-20")
def test_mcp_takes_one_more_name_and_no_more_origins():
    plain = create_server().settings.transport_security
    peer = create_server(peer="mcp:8090").settings.transport_security

    assert plain is not None
    assert peer is not None
    assert peer.allowed_hosts == [*plain.allowed_hosts, "mcp:8090"]
    assert peer.allowed_origins == plain.allowed_origins
    assert peer.enable_dns_rebinding_protection


def free_ports(count: int) -> list[int]:
    sockets = [socket.create_server(("127.0.0.1", 0)) for _ in range(count)]
    ports = [s.getsockname()[1] for s in sockets]
    for s in sockets:
        s.close()
    return ports


async def _through_edge(edge_for: int, requests: int = 1) -> list[bytes]:

    async def echo(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        writer.write(b"got " + await reader.read())
        writer.close()

    upstream = await asyncio.start_server(echo, "127.0.0.1", 0)
    port = edge_for or upstream.sockets[0].getsockname()[1]
    front = await asyncio.start_server(edge.Edge("127.0.0.1", port).handle, "127.0.0.1", 0)
    out = []
    for n in range(requests):
        reader, writer = await asyncio.open_connection(*front.sockets[0].getsockname())
        writer.write(b"%d" % n)
        writer.write_eof()
        try:
            out.append(await reader.read())
        except ConnectionResetError:
            out.append(b"")
        writer.close()
    upstream.close()
    front.close()
    return out


@pytest.mark.req("REQ-20")
def test_the_edge_forwards_both_ways():
    assert asyncio.run(_through_edge(0, requests=2)) == [b"got 0", b"got 1"]


@pytest.mark.req("REQ-20")
def test_the_edge_closes_a_connection_to_a_server_that_is_down():
    [port] = free_ports(1)

    assert asyncio.run(_through_edge(port)) == [b""]


@pytest.mark.req("REQ-20")
def test_the_edge_refuses_connections_over_its_cap(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(edge, "MAX_CONNECTIONS", 0)

    assert asyncio.run(_through_edge(0)) == [b""]


@pytest.mark.req("REQ-20")
def test_the_edge_drops_a_connection_that_stays_silent(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(edge, "IDLE_S", 0.1)

    async def silent() -> bytes:
        never = asyncio.Event()

        async def hang(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
            await never.wait()

        upstream = await asyncio.start_server(hang, "127.0.0.1", 0)
        port = upstream.sockets[0].getsockname()[1]
        front = await asyncio.start_server(edge.Edge("127.0.0.1", port).handle, "127.0.0.1", 0)
        reader, _ = await asyncio.open_connection(*front.sockets[0].getsockname())
        return await asyncio.wait_for(reader.read(), 5)

    assert asyncio.run(silent()) == b""


@pytest.mark.req("REQ-20")
def test_the_edge_forwards_the_servers_and_the_inspector():
    assert {**health.PORTS, "inspector": 6274} == edge.FORWARDS


@pytest.mark.req("REQ-20")
def test_the_edge_listens_until_sigterm(monkeypatch: pytest.MonkeyPatch):
    ports: dict[str, int] = dict(zip(("api", "mcp"), free_ports(2), strict=True))
    monkeypatch.setattr(edge, "published_address", lambda: "127.0.0.1")
    monkeypatch.setattr(health, "PORTS", ports)
    monkeypatch.setattr(health, "INSPECTOR_PORT", next(iter(ports.values())))

    async def run_edge() -> bool:
        task = asyncio.create_task(edge.serve(ports))
        up = await asyncio.to_thread(wait_until, lambda: health.healthy("edge"), 5)
        os.kill(os.getpid(), signal.SIGTERM)
        await asyncio.wait_for(task, 10)
        return up

    assert asyncio.run(run_edge())


@pytest.mark.req("REQ-20")
def test_the_edge_entry_point_names_itself(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv(run.CONTAINER_ENV, "1")
    monkeypatch.setenv(run.WORK_DIR_ENV, str(tmp_path))
    monkeypatch.setattr(edge, "main", lambda: None)

    assert run.main(["edge"]) == 0
    assert (tmp_path / "service").read_text() == "edge"


@pytest.mark.req("REQ-20")
@pytest.mark.slow
@pytest.mark.parametrize("service", ["api", "mcp", "dash"])
def test_a_service_starts_answers_its_probe_and_stops_on_sigterm(service: str, tmp_path: Path):
    [port] = free_ports(1)
    code = (
        f"import adapters.container.health as h, adapters.container.run as r\nh.PORTS['{service}'] = {port}\n"
        f"raise SystemExit(r.main(['{service}']))\n"
    )
    env = os.environ | {
        run.CONTAINER_ENV: "1",
        run.DATA_DIR_ENV: str(tmp_path / "data"),
        run.WORK_DIR_ENV: str(tmp_path),
    }
    process = subprocess.Popen([sys.executable, "-B", "-c", code], env=env, cwd=ROOT, stderr=subprocess.PIPE)  # noqa: S603
    kept = health.PORTS[service]
    health.PORTS[service] = port
    try:
        up = wait_until(lambda: health.healthy(service) or process.poll() is not None, 60, poll_s=0.2)
        assert up, process.poll()
        assert health.healthy(service), process.poll()
        bad_host = request(port, "/mcp" if service == "mcp" else "/", host="evil.example")[0]
        assert bad_host in (403, 404, 405, 421)
        assert service != "mcp" or bad_host == 421
    finally:
        health.PORTS[service] = kept
        process.terminate()
        code_left = process.wait(timeout=30)
    assert code_left in (0, -15)


@pytest.mark.req("REQ-28")
def test_with_a_socket_the_notes_and_the_dashboard_use_the_sidecar(tmp_path: Path) -> None:
    from adapters.sidecar_client import SidecarServiceNotes
    from adapters.telemetry.sqlite import SqliteRunStore
    from wiring import ReaderConfig

    remote = ReaderConfig(provider="none", out_dir=tmp_path, run_db=tmp_path / "r.db", sidecar_socket=tmp_path / "s")
    local = remote.model_copy(update={"sidecar_socket": None})
    store = run.service_notes(local)

    assert isinstance(run.service_notes(remote), SidecarServiceNotes)
    assert sorted(run.dash_store(remote)) == ["cancel", "connect"]
    assert isinstance(store, SqliteRunStore)
    assert run.dash_store(local) == {}
    store.close()
