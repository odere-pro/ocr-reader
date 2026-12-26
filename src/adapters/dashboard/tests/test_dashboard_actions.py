from __future__ import annotations

import http.client
import json
import os
import socket
import stat
import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import pytest
from typer.testing import CliRunner

from adapters.cli.app import app as cli_app
from adapters.cli.app import dash_context
from adapters.container.inspector import FileSwitch
from adapters.container.run import dash_context as container_context
from adapters.dashboard import Dashboard, serve
from adapters.dashboard.context import DashboardContext
from adapters.dashboard.server import MAX_BODY, SECURITY_HEADERS
from adapters.dashboard.views.config import GROUPS, HIDDEN, config_rows
from wiring import ReaderConfig

from .static_build import INDEX, built

DOCS = "http://127.0.0.1:8000/docs"


@dataclass
class FakeSwitch:
    now: str = "off"
    asked: list[str] = field(default_factory=list)

    def state(self) -> str:
        return self.now

    def turn_on(self) -> None:
        self.asked.append("on")
        self.now = "starting"

    def turn_off(self) -> None:
        self.asked.append("off")
        self.now = "off"


class Page:
    def __init__(self, port: int) -> None:
        self.port, self.host = port, f"127.0.0.1:{port}"

    def send(self, method: str, path: str, body: str | None = None, **headers: str) -> http.client.HTTPResponse:
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        conn.request(method, path, body=body, headers={"Host": self.host} | headers)
        reply = conn.getresponse()
        reply.text = reply.read().decode()  # type: ignore[attr-defined]
        conn.close()
        return reply

    def csrf(self, path: str = "/inspector") -> str:
        token = self.data(path)["csrf"]
        assert len(token) == 64
        return token

    def data(self, path: str) -> dict[str, Any]:
        reply = self.send("GET", f"/api{path}")
        assert (reply.status, reply.headers["Content-Type"]) == (200, "application/json; charset=utf-8")
        return json.loads(reply.text)  # type: ignore[attr-defined]

    def post(self, path: str, token: str | None = None, **headers: str) -> http.client.HTTPResponse:
        given = {"Origin": f"http://{self.host}", "Content-Type": "application/x-www-form-urlencoded"}
        sent = {k: v for k, v in (given | headers).items() if v}
        return self.send("POST", path, urlencode({"csrf": self.csrf() if token is None else token}), **sent)


@pytest.fixture
def switch() -> FakeSwitch:
    return FakeSwitch()


@pytest.fixture
def context(switch: FakeSwitch) -> DashboardContext:
    return DashboardContext(
        api_docs=DOCS, config=ReaderConfig(), config_source="defaults", check_model=lambda: (True, "all is <well>"),
        inspector=switch, inspector_url="http://127.0.0.1:6274/",
    )  # fmt: skip


@pytest.fixture
def ui(tmp_path: Path, context: DashboardContext) -> Iterator[Page]:
    server = serve(tmp_path / "x.db", port=0, context=context, static=built(tmp_path))
    threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()
    try:
        yield Page(server.server_address[1])
    finally:
        server.shutdown()
        server.server_close()


@pytest.mark.req("REQ-26")
def test_swagger_goes_to_the_configured_address_whatever_the_host_header(ui: Page):
    reply = ui.send("GET", "/swagger", Host="localhost:1")
    assert (reply.status, reply.headers["Location"]) == (302, DOCS)


@pytest.mark.req("REQ-26")
def test_the_container_takes_the_published_ports(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("OCR_READER_API_PORT", "18000")
    monkeypatch.setenv("OCR_READER_INSPECTOR_PORT", "16274")
    ctx = container_context(ReaderConfig(provider="none"))
    assert ctx.api_docs == "http://127.0.0.1:18000/docs"
    assert ctx.inspector_url == "http://127.0.0.1:16274/"
    assert ctx.check_model is None
    assert "config file" not in ctx.config_change


@pytest.mark.req("REQ-26")
@pytest.mark.parametrize("port", ["", "x", "0", "70000", "80/@evil.example", "-1", "٣"])
def test_a_port_that_is_no_port_is_ignored(port: str, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("OCR_READER_API_PORT", port)
    assert container_context(ReaderConfig(provider="none")).api_docs == DOCS


@pytest.mark.req("REQ-26")
def test_each_setting_is_shown_or_hidden_on_purpose():
    shown = [name for names in GROUPS.values() for name in names]
    assert len(shown) == len(set(shown))
    assert set(shown) | HIDDEN == set(ReaderConfig.model_fields)
    assert not set(shown) & HIDDEN


@pytest.mark.req("REQ-26")
def test_the_config_page_shows_values_defaults_and_where_they_come_from(ui: Page):
    data = ui.data("/config")
    assert (data["available"], data["can_check"], data["source"], data["said"]) == (True, True, "defaults", None)
    assert data["change"] == DashboardContext().config_change
    model = data["groups"][0]
    assert model["name"] == "Model"
    assert model["help"]
    assert [c["name"] for c in model["table"]["columns"]] == ["setting", "value", "default", "changed"]
    assert all(c["help"] for c in model["table"]["columns"])
    assert ["num_ctx", "8192", "8192", ""] in model["table"]["rows"]
    assert ["model", "qwen3.5:latest", "qwen3.5:latest", ""] in model["table"]["rows"]


@pytest.mark.req("REQ-26")
def test_a_dashboard_without_a_config_says_so(tmp_path: Path):
    data = json.loads(Dashboard(tmp_path / "x.db").config())
    assert (data["available"], data["can_check"], data["groups"]) == (False, False, [])


@pytest.mark.req("REQ-26")
def test_a_changed_setting_is_marked():
    rows = {r["setting"]: r for rows in config_rows(ReaderConfig(dpi=123)).values() for r in rows}
    assert (rows["dpi"]["value"], rows["dpi"]["default"], rows["dpi"]["changed"]) == ("123", "200", "yes")
    assert rows["num_ctx"]["changed"] == ""


@pytest.mark.req("REQ-26")
def test_a_password_in_the_model_address_is_not_shown():
    rows = config_rows(ReaderConfig(base_url="http://user:hunter2@127.0.0.1:11434/x?key=abc"))
    text = str(rows)
    assert "127.0.0.1:11434" in text
    assert "hunter2" not in text
    assert "abc" not in text


@pytest.mark.req("REQ-26")
@pytest.mark.parametrize("url", ["http://[::1", "http://127.0.0.1:99999999", "not a url"])
def test_a_broken_model_address_breaks_nothing(url: str):
    assert config_rows(ReaderConfig(base_url=url))


@pytest.mark.req("REQ-26")
def test_the_home_folder_is_not_spelled_out():
    assert str(Path.home()) not in str(config_rows(ReaderConfig(out_dir=Path.home() / "out")))


@pytest.mark.req("REQ-26")
def test_the_host_dashboard_reads_the_config_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    file = tmp_path / "c.toml"
    file.write_text('provider = "none"\n')
    monkeypatch.setenv("OCR_READER_CONFIG", str(file))
    assert dash_context(None).config.provider == "none"
    assert dash_context(None).check_model is None
    monkeypatch.delenv("OCR_READER_CONFIG")
    ctx = dash_context(None)
    assert ctx.config.provider == "ollama"
    assert ctx.check_model is not None
    assert ctx.inspector is None


@pytest.mark.req("REQ-26")
def test_doctor_without_a_model_says_so(tmp_path: Path):
    file = tmp_path / "c.toml"
    file.write_text(f'provider = "none"\nrecipes_dir = "{tmp_path}"\n')
    result = CliRunner().invoke(cli_app, ["doctor", "-c", str(file)])
    assert result.exit_code == 0, result.output
    assert "no model" in result.output


@pytest.mark.req("REQ-26")
def test_the_connection_check_shows_its_result_as_data(ui: Page):
    reply = ui.post("/config/check")
    assert (reply.status, reply.headers["Location"]) == (303, "/config")
    said = ui.data("/config")["said"]
    assert (said["ok"], said["text"]) == (True, "all is <well>")
    assert said["at"].endswith(" UTC")


@pytest.mark.req("REQ-26")
def test_a_check_that_crashes_is_a_result(tmp_path: Path, context: DashboardContext):
    def broken() -> tuple[bool, str]:
        raise RuntimeError("secret path")

    server = serve(tmp_path / "x.db", port=0, context=replace(context, check_model=broken))
    threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()
    try:
        ui = Page(server.server_address[1])
        assert ui.post("/config/check").status == 303
        said = ui.data("/config")["said"]
        assert (said["ok"], said["text"]) == (False, "It did not work (RuntimeError).")
    finally:
        server.shutdown()
        server.server_close()


@pytest.mark.req("REQ-26")
def test_the_inspector_is_turned_on_and_off(ui: Page, switch: FakeSwitch):
    assert ui.post("/inspector/on").headers["Location"] == "/inspector"
    assert ui.post("/inspector/off").status == 303
    assert switch.asked == ["on", "off"]


@pytest.mark.req("REQ-26")
def test_the_open_link_is_there_only_while_it_is_on(ui: Page, switch: FakeSwitch):
    for state, url in (("off", None), ("starting", None), ("on", "http://127.0.0.1:6274/"), ("stopping", None)):
        switch.now = state
        data = ui.data("/inspector")
        assert (data["state"], data["url"]) == (state, url)


@pytest.mark.req("REQ-26")
@pytest.mark.parametrize(
    ("state", "action"),
    [("off", "on"), ("failed", "on"), ("on", "off"), ("starting", "off"), ("stopping", None), ("unavailable", None)],
)
def test_each_state_of_the_inspector_has_its_text_and_button(
    ui: Page, switch: FakeSwitch, state: str, action: str | None
):
    switch.now = state
    data = ui.data("/inspector")
    assert data["action"] == action
    assert data["text"].endswith((".", "inspector"))


@pytest.mark.req("REQ-26")
def test_the_navigation_opens_the_inspector_when_it_is_on_else_its_page(ui: Page, switch: FakeSwitch):
    for state in ("off", "starting"):
        switch.now = state
        shown = ui.send("GET", "/inspector/open")
        assert (shown.status, shown.text) == (200, INDEX)  # type: ignore[attr-defined]
    switch.now = "on"
    reply = ui.send("GET", "/inspector/open?url=http://evil.example", Host="localhost:1")
    assert (reply.status, reply.headers["Location"]) == (302, "http://127.0.0.1:6274/")
    assert ui.send("GET", "/inspector").status == 200


@pytest.mark.req("REQ-26")
def test_the_host_navigation_opens_an_inspector_that_listens(tmp_path: Path):
    listener = socket.create_server(("127.0.0.1", 0))
    url = f"http://127.0.0.1:{listener.getsockname()[1]}/"
    server = serve(tmp_path / "x.db", port=0, context=DashboardContext(inspector_url=url), static=built(tmp_path))
    threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()
    try:
        ui = Page(server.server_address[1])
        reply = ui.send("GET", "/inspector/open")
        assert (reply.status, reply.headers["Location"]) == (302, url)
        listener.close()
        reply = ui.send("GET", "/inspector/open")
        assert reply.status == 200
        assert "docker compose up -d" in ui.data("/inspector")["text"]
    finally:
        listener.close()
        server.shutdown()
        server.server_close()


@pytest.mark.req("REQ-26")
def test_without_a_switch_the_page_names_the_command(tmp_path: Path):
    server = serve(tmp_path / "x.db", port=0)
    threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()
    try:
        ui = Page(server.server_address[1])
        data = ui.data("/inspector")
        assert "make server mcp" in data["text"]
        assert (data["state"], data["url"], data["action"]) == ("host", None, None)
    finally:
        server.shutdown()
        server.server_close()


@pytest.mark.req("REQ-26")
@pytest.mark.parametrize(
    "headers",
    [
        {"Origin": ""},
        {"Origin": "null"},
        {"Origin": "http://evil.example"},
        {"Origin": "http://127.0.0.1:1"},
        {"Origin": "https://127.0.0.1"},
        {"Sec-Fetch-Site": "cross-site"},
        {"Sec-Fetch-Site": "same-site"},
    ],
)
def test_a_post_of_another_page_is_refused(ui: Page, switch: FakeSwitch, headers: dict[str, str]):
    assert ui.post("/inspector/on", **headers).status == 403
    assert switch.asked == []


@pytest.mark.req("REQ-26")
@pytest.mark.parametrize("token", ["", "0" * 64, "å"])
def test_a_post_without_the_token_of_the_page_is_refused(ui: Page, switch: FakeSwitch, token: str):
    assert ui.post("/inspector/on", token).status == 403
    assert switch.asked == []


@pytest.mark.req("REQ-26")
def test_a_post_to_another_host_name_is_refused(ui: Page, switch: FakeSwitch):
    reply = ui.post("/inspector/on", Host="evil.example", Origin="http://evil.example")
    assert reply.status == 421
    assert switch.asked == []


@pytest.mark.req("REQ-26")
def test_a_post_that_is_too_large_or_odd_is_refused(ui: Page, switch: FakeSwitch):
    token = ui.csrf()
    origin, form = f"http://{ui.host}", "application/x-www-form-urlencoded"
    big = f"csrf={token}&x=" + "a" * MAX_BODY
    assert ui.send("POST", "/inspector/on", big, **{"Origin": origin, "Content-Type": form}).status == 413
    assert ui.post("/inspector/on", token, **{"Content-Type": "text/plain"}).status == 415
    assert ui.post("/inspector/on", token, **{"Content-Length": "9" * 5000}).status == 413
    for length in ("-1", "x"):
        assert ui.post("/inspector/on", token, **{"Content-Length": length}).status == 400
    assert ui.post("/nothing").status == 404
    assert ui.post("/config").status == 404
    assert ui.send("GET", "/inspector/on").status == 404
    assert switch.asked == []


@pytest.mark.req("REQ-26")
def test_every_page_has_the_security_headers(ui: Page):
    pages = [ui.send("GET", path) for path in ("/", "/swagger", "/api/config", "/static/app.js", "/api/run/none")]
    for reply in (*pages, ui.post("/inspector/on")):
        for name, value in SECURITY_HEADERS.items():
            assert reply.headers[name] == value
    csp = SECURITY_HEADERS["Content-Security-Policy"]
    for part in ("default-src 'none'", "form-action 'self'", "frame-ancestors 'none'", "base-uri 'none'"):
        assert part in csp
    for kind in ("script", "style", "font", "connect"):
        assert f"{kind}-src 'self';" in csp
    assert "unsafe" not in csp
    assert SECURITY_HEADERS["Cross-Origin-Resource-Policy"] == "same-origin"
    assert not [name for reply in pages for name in reply.headers if name.lower().startswith("access-control")]
    assert SECURITY_HEADERS["Referrer-Policy"] == "same-origin"


@pytest.mark.req("REQ-26")
def test_a_switch_that_cannot_write_is_shown(ui: Page, switch: FakeSwitch, monkeypatch: pytest.MonkeyPatch):
    def full() -> None:
        raise OSError("disk full at /secret")

    monkeypatch.setattr(switch, "turn_on", full)
    assert ui.post("/inspector/on").status == 303
    said = ui.data("/inspector")["said"]
    assert (said["ok"], said["text"]) == (False, "It did not work (OSError).")


@pytest.mark.req("REQ-26")
def test_actions_are_logged_without_the_token(ui: Page, caplog: pytest.LogCaptureFixture):
    with caplog.at_level("INFO", logger="ocr_reader.dashboard"):
        token = ui.csrf()
        ui.post("/inspector/on", token)
        ui.post("/inspector/off", "0" * 64)
    messages = [r.getMessage() for r in caplog.records]
    assert "inspector turned on" in messages
    assert "action refused" in messages
    assert token not in caplog.text


def status(folder: Path, text: str) -> None:
    (folder / "status.json").write_text(text)


@pytest.mark.req("REQ-26")
def test_the_switch_is_unavailable_without_the_service_and_off_by_default(tmp_path: Path):
    assert FileSwitch(tmp_path / "none").state() == "unavailable"
    switch = FileSwitch(tmp_path)
    assert switch.state() == "unavailable"
    status(tmp_path, '{"state": "off"}')
    assert switch.state() == "off"


@pytest.mark.req("REQ-26")
def test_a_silent_service_is_unavailable(tmp_path: Path):
    status(tmp_path, '{"state": "on"}')
    old = time.time() - 60
    os.utime(tmp_path / "status.json", (old, old))
    assert FileSwitch(tmp_path).state() == "unavailable"


@pytest.mark.req("REQ-26")
def test_turning_on_writes_a_private_request(tmp_path: Path):
    status(tmp_path, '{"state": "off"}')
    switch = FileSwitch(tmp_path)
    switch.turn_on()
    request = tmp_path / "inspector.json"
    assert request.read_text() == '{"on": true}'
    assert stat.S_IMODE(request.stat().st_mode) == 0o600
    assert switch.state() == "starting"
    status(tmp_path, '{"state": "on"}')
    assert switch.state() == "on"
    switch.turn_off()
    assert request.read_text() == '{"on": false}'
    assert switch.state() == "stopping"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["inspector.json", "status.json"]


@pytest.mark.req("REQ-26")
@pytest.mark.parametrize("text", ["", "{", "[]", '{"state": "<b>"}', '{"state": 1}', "x" * 5000])
def test_an_odd_status_is_unavailable(tmp_path: Path, text: str):
    status(tmp_path, text)
    assert FileSwitch(tmp_path).state() == "unavailable"


@pytest.mark.req("REQ-26")
def test_a_planted_link_or_pipe_is_not_followed(tmp_path: Path):
    secret = tmp_path / "secret"
    secret.write_text('{"state": "on"}')
    (tmp_path / "status.json").symlink_to(secret)
    assert FileSwitch(tmp_path).state() == "unavailable"
    (tmp_path / "status.json").unlink()
    os.mkfifo(tmp_path / "status.json")
    assert FileSwitch(tmp_path).state() == "unavailable"
    (tmp_path / "status.json").unlink()
    (tmp_path / "status.json").mkdir()
    assert FileSwitch(tmp_path).state() == "unavailable"
    (tmp_path / "inspector.json").symlink_to(secret)
    FileSwitch(tmp_path).turn_on()
    assert secret.read_text() == '{"state": "on"}'


@pytest.mark.req("REQ-26")
def test_a_click_is_forgotten_when_the_service_restarts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    switch = FileSwitch(tmp_path)
    switch.turn_on()
    status(tmp_path, '{"state": "failed"}')
    assert switch.state() == "starting"
    monkeypatch.setattr("adapters.container.inspector.RETRY_S", 0.0)
    assert switch.state() == "failed"
    status(tmp_path, '{"state": "off"}')
    assert switch.state() == "starting"
    monkeypatch.setattr("adapters.container.inspector.PENDING_S", 0.0)
    assert switch.state() == "off"


@pytest.mark.req("REQ-26")
def test_a_planted_folder_does_not_refuse_the_click(tmp_path: Path):
    (tmp_path / "inspector.json" / "deep").mkdir(parents=True)
    FileSwitch(tmp_path).turn_off()
    assert (tmp_path / "inspector.json").read_text() == '{"on": false}'


@pytest.mark.req("REQ-26")
def test_clicks_at_the_same_time_leave_one_whole_request(tmp_path: Path):
    switch = FileSwitch(tmp_path)
    threads = [threading.Thread(target=switch.turn_on if i % 2 else switch.turn_off) for i in range(20)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert (tmp_path / "inspector.json").read_text() in ('{"on": true}', '{"on": false}')
    assert [p.name for p in tmp_path.iterdir()] == ["inspector.json"]
