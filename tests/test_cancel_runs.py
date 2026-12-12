"""Cancel of a running job from outside its process: through the API and through the dashboard."""

from __future__ import annotations

import http.client
import re
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import urlencode

import pytest

pytest.importorskip("fastapi")

from adapters.api.app import create_app
from adapters.dashboard import serve
from adapters.dashboard.actions import Actions
from adapters.dashboard.context import DashboardContext
from adapters.telemetry.cancels import KEEP_REQUESTS, SqliteRunCancels
from adapters.telemetry.progress import CANCELLING, RUNNING, STALLED, STALLED_S, active_jobs
from adapters.telemetry.schema import connect
from adapters.telemetry.sqlite import SqliteRunStore, open_read_only
from application import job_scope
from application.cancel_runs import CancelRuns
from application.ports import OCRResult, PageImage, ParseRequest, ParseResult
from domain.errors import ConfigurationError, StorageFailed
from tests.waiting import wait_until
from wiring import ReaderConfig, build_service, build_worker_service

from .test_api import LocalClient
from .test_use_case import GOOD_MD, scan_pdf

WAIT_S = 10.0  # generous: only a hang may reach it


class SlowOCR:
    """A model that answers only when its job is stopped, as a sent call does: it looks at the job while it waits."""

    def __init__(self) -> None:
        self.started = threading.Event()

    def transcribe(self, page: PageImage, *, model: str, repair_context: object = None) -> OCRResult:
        self.started.set()
        end = time.monotonic() + WAIT_S
        while time.monotonic() < end:
            job_scope.check()
            time.sleep(0.02)  # lint-tests: ok the fake model stays busy until the job is cancelled
        return OCRResult(markdown=GOOD_MD, model=model, seconds=0.0)


@pytest.fixture
def db(tmp_path: Path) -> Path:
    path = tmp_path / "out" / "ocr-reader.db"
    SqliteRunStore(path).close()
    return path


@pytest.fixture
def config(tmp_path: Path) -> ReaderConfig:
    return ReaderConfig(provider="none", out_dir=tmp_path / "out", recipes_dir=tmp_path / "recipes")


@pytest.fixture
def ocr() -> SlowOCR:
    return SlowOCR()


def start(db: Path, run: str = "r1", seconds_ago: float = 0.0) -> None:
    ts = (datetime.now(UTC) - timedelta(seconds=seconds_ago)).isoformat(timespec="milliseconds")
    with closing(connect(db)) as c, c:
        c.execute(
            "INSERT INTO events (ts, run_id, job_id, event, level, fields_json) "
            "VALUES (?, ?, 'j1', 'job.started', 'info', '{\"filename\": \"a.pdf\"}')",
            (ts, run),
        )


def jobs(db: Path):
    with closing(open_read_only(db)) as c:
        return active_jobs(c)


def wait_for(check: Callable[[], object]) -> None:
    assert wait_until(check, WAIT_S), "never happened"


class Running:
    """One parse in a thread of its own."""

    def __init__(self, config: ReaderConfig, ocr: SlowOCR) -> None:
        self.service = build_service(config, ocr=ocr)
        self.results: list[ParseResult] = []
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()
        assert ocr.started.wait(WAIT_S)
        self.db = config.out_dir / "ocr-reader.db"
        wait_for(lambda: jobs(self.db))
        self.run_id = jobs(self.db)[0].run_id

    def _run(self) -> None:
        self.results.append(self.service.parse(ParseRequest(data=scan_pdf(), filename="a.pdf")))

    def result(self) -> ParseResult:
        self.thread.join(WAIT_S)
        assert self.results
        return self.results[0]


@pytest.fixture
def running(config: ReaderConfig, ocr: SlowOCR) -> Iterator[Running]:
    run = Running(config, ocr)
    yield run
    run.service.cancel_run(run.run_id)
    run.thread.join(WAIT_S)
    run.service.close()


# ------------------------------------------------------------------ the service


@pytest.mark.req("REQ-22")
def test_a_running_job_stops_when_another_process_asks(running: Running):
    other = SqliteRunCancels(running.db)
    began = time.monotonic()
    assert other.request(running.run_id)
    result = running.result()
    assert time.monotonic() - began < WAIT_S / 2
    assert (result.metadata.status, result.metadata.error_code) == ("failed", "cancelled")
    wait_for(lambda: not jobs(running.db))


@pytest.mark.req("REQ-22")
def test_the_service_lists_and_cancels_its_running_jobs(running: Running):
    service = running.service
    assert isinstance(service, CancelRuns)
    (job,) = service.active_runs()
    assert (job["run_id"], job["state"], job["filename"]) == (running.run_id, RUNNING, "a.pdf")
    assert service.cancel_run(running.run_id)
    assert running.result().metadata.error_code == "cancelled"
    assert not service.cancel_run(running.run_id)  # it ended


@pytest.mark.req("REQ-22")
def test_without_a_run_database_there_is_nothing_to_cancel():
    worker = build_worker_service()
    with pytest.raises(StorageFailed):
        worker.cancel_run("r1")
    with pytest.raises(StorageFailed):
        worker.active_runs()


@pytest.mark.req("REQ-22")
def test_a_closed_service_cancels_nothing(config: ReaderConfig):
    service = build_service(config)
    service.close()
    with pytest.raises(ConfigurationError):
        service.cancel_run("r1")


# ------------------------------------------------------------------ the request table


@pytest.mark.req("REQ-22")
def test_only_a_job_in_progress_can_be_cancelled(db: Path):
    cancels = SqliteRunCancels(db)
    assert not cancels.request("unknown")
    start(db)
    assert not cancels.requested("r1")
    assert cancels.request("r1")
    assert cancels.request("r1")  # a second click changes nothing
    assert SqliteRunCancels(db).requested("r1")
    assert not SqliteRunCancels(db).requested("r2")
    assert jobs(db)[0].state == CANCELLING


@pytest.mark.req("REQ-22")
def test_a_stalled_job_leaves_the_list_at_once(db: Path):
    start(db, seconds_ago=STALLED_S + 60)
    assert SqliteRunCancels(db).request("r1")
    assert jobs(db) == []
    assert SqliteRunCancels(db).requested("r1")  # its process may live after all


@pytest.mark.req("REQ-22")
def test_a_job_that_never_answers_its_cancel_can_be_cancelled_again(db: Path):
    start(db)
    cancels = SqliteRunCancels(db)
    assert cancels.request("r1")
    old = (datetime.now(UTC) - timedelta(seconds=STALLED_S + 60)).isoformat(timespec="milliseconds")
    with closing(connect(db)) as c, c:
        c.execute("UPDATE events SET ts = ?", (old,))
    assert jobs(db)[0].state == STALLED
    assert cancels.request("r1")
    assert jobs(db) == []


@pytest.mark.req("REQ-22")
def test_an_old_request_is_forgotten(db: Path):
    cancels = SqliteRunCancels(db)
    old = (datetime.now(UTC) - KEEP_REQUESTS - timedelta(minutes=1)).isoformat(timespec="milliseconds")
    with closing(connect(db)) as c, c:
        c.execute("INSERT INTO cancel_requests VALUES ('old', ?)", (old,))
    start(db)
    cancels.request("r1")
    with closing(open_read_only(db)) as c:
        assert [r[0] for r in c.execute("SELECT run_id FROM cancel_requests")] == ["r1"]


@pytest.mark.req("REQ-22")
def test_the_table_is_not_read_at_every_check(db: Path):
    now = [0.0]
    cancels = SqliteRunCancels(db, clock=lambda: now[0])
    start(db)
    assert not cancels.requested("r1")
    SqliteRunCancels(db).request("r1")
    assert not cancels.requested("r1")
    now[0] += 1.0
    assert cancels.requested("r1")


@pytest.mark.req("REQ-22")
def test_a_database_without_the_table_cancels_nothing_and_breaks_no_page(db: Path):
    start(db)
    with closing(connect(db)) as c, c:
        c.execute("DROP TABLE cancel_requests")
    assert not SqliteRunCancels(db).requested("r1")
    assert jobs(db)[0].state == RUNNING
    with pytest.raises(StorageFailed):
        SqliteRunCancels(db).request("r1")


@pytest.mark.req("REQ-22")
def test_a_missing_database_is_never_made(tmp_path: Path):
    cancels = SqliteRunCancels(tmp_path / "no.db")
    assert not cancels.requested("r1")
    assert cancels.active() == []
    assert not cancels.request("r1")
    assert not (tmp_path / "no.db").exists()


# ------------------------------------------------------------------ the API


@pytest.fixture
def client(config: ReaderConfig, ocr: SlowOCR) -> Iterator[LocalClient]:
    with LocalClient(create_app(lambda: build_service(config, ocr=ocr))) as c:  # type: ignore[arg-type,return-value]
        yield c


@pytest.mark.req("REQ-22")
def test_the_api_cancels_a_parse_that_is_running(client: LocalClient, ocr: SlowOCR):
    replies = []
    files = {"file": ("a.pdf", scan_pdf(), "application/pdf")}
    thread = threading.Thread(target=lambda: replies.append(client.post("/v1/statements/parse", files=files)))
    thread.start()
    assert ocr.started.wait(WAIT_S)
    (job,) = client.get("/v1/runs/active").json()["jobs"]
    reply = client.post(f"/v1/runs/{job['run_id']}/cancel")
    assert (reply.status_code, reply.json()) == (202, {"run_id": job["run_id"], "state": "cancelling"})
    thread.join(WAIT_S)
    assert replies[0].status_code == 499
    assert replies[0].json()["problem"]["code"] == "cancelled"
    assert client.get("/v1/runs/active").json() == {"jobs": []}


@pytest.mark.req("REQ-22")
def test_the_api_knows_no_job_that_is_not_running(client: LocalClient):
    assert client.post("/v1/runs/nothing/cancel").status_code == 404


@pytest.mark.req("REQ-22")
@pytest.mark.parametrize("origin", ["http://evil.example", "null", "http://[::1"])
def test_the_api_refuses_a_cancel_of_another_page(client: LocalClient, config: ReaderConfig, origin: str):
    db = config.out_dir / "ocr-reader.db"
    start(db)
    assert client.post("/v1/runs/r1/cancel", headers={"Origin": origin}).status_code == 403
    assert not SqliteRunCancels(db).requested("r1")


# ------------------------------------------------------------------ the dashboard


class Ui:
    def __init__(self, port: int) -> None:
        self.port, self.host = port, f"127.0.0.1:{port}"

    def send(self, method: str, path: str, body: str | None = None, **headers: str) -> tuple[int, str, str]:
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        conn.request(method, path, body=body, headers={"Host": self.host} | headers)
        reply = conn.getresponse()
        text = reply.read().decode()
        conn.close()
        return reply.status, reply.headers.get("Location", ""), text

    def cancel(self, run: str, token: str, **headers: str) -> tuple[int, str, str]:
        given = {"Origin": f"http://{self.host}", "Content-Type": "application/x-www-form-urlencoded"} | headers
        return self.send("POST", "/progress/cancel", urlencode({"csrf": token, "run_id": run}), **given)


@pytest.fixture
def ui(db: Path) -> Iterator[Ui]:
    server = serve(db, port=0)
    threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()
    yield Ui(server.server_address[1])
    server.shutdown()
    server.server_close()


def token_of(text: str) -> str:
    found = re.search(r'name="csrf" value="([0-9a-f]{64})"', text)
    assert found
    return found.group(1)


@pytest.mark.req("REQ-22")
@pytest.mark.parametrize("path", ["/", "/progress", "/run/r1"])
def test_each_page_with_a_running_job_has_its_cancel_button(ui: Ui, db: Path, path: str):
    assert "/progress/cancel" not in ui.send("GET", path)[2]
    start(db)
    text = ui.send("GET", path)[2]
    assert 'action="/progress/cancel"' in text
    assert 'name="run_id" value="r1"' in text


@pytest.mark.req("REQ-22")
def test_a_click_asks_the_job_to_stop_and_the_button_goes(ui: Ui, db: Path):
    start(db)
    status, location, _ = ui.cancel("r1", token_of(ui.send("GET", "/progress")[2]))
    assert (status, location) == (303, "/progress")
    assert SqliteRunCancels(db).requested("r1")
    text = ui.send("GET", "/progress")[2]
    assert "cancelling" in text
    assert "/progress/cancel" not in text


@pytest.mark.req("REQ-22")
def test_a_job_that_ended_before_the_click_is_told(ui: Ui, db: Path, monkeypatch: pytest.MonkeyPatch):
    start(db)
    token = token_of(ui.send("GET", "/progress")[2])
    assert ui.cancel("gone", token)[0] == 303
    assert "not running" in ui.send("GET", "/progress")[2]
    monkeypatch.setattr("adapters.dashboard.actions.RECENT_S", 0.0)
    assert "not running" not in ui.send("GET", "/progress")[2]


@pytest.mark.req("REQ-22")
def test_a_cancel_does_not_wait_for_a_slow_model_check(db: Path):
    entered, release = threading.Event(), threading.Event()

    def slow() -> tuple[bool, str]:
        entered.set()
        release.wait(WAIT_S)
        return True, ""

    start(db)
    actions = Actions(DashboardContext(check_model=slow), SqliteRunCancels(db).request)
    check = threading.Thread(target=actions.run, args=("/config/check",))
    check.start()
    try:
        assert entered.wait(WAIT_S)
        cancel = threading.Thread(target=actions.run, args=("/progress/cancel", b"run_id=r1"), daemon=True)
        cancel.start()
        cancel.join(WAIT_S / 2)
        assert SqliteRunCancels(db).requested("r1")
    finally:
        release.set()
        check.join()


@pytest.mark.req("REQ-22")
def test_a_cancel_of_another_page_or_without_the_token_is_refused(ui: Ui, db: Path):
    start(db)
    token = token_of(ui.send("GET", "/progress")[2])
    assert ui.cancel("r1", token, Origin="http://evil.example")[0] == 403
    assert ui.cancel("r1", "0" * 64)[0] == 403
    assert not SqliteRunCancels(db).requested("r1")
