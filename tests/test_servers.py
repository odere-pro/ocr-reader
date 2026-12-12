"""`ocr-reader servers`: background start, graceful stop (SIGTERM, then SIGKILL), pid files and status."""

from __future__ import annotations

import inspect
import json
import os
import socket
import stat
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import pytest
from typer.testing import CliRunner

from adapters.cli import port_owner, servers
from adapters.cli.app import app, dash
from adapters.cli.port_owner import DOCKER, OCR_READER, OTHER, Owner
from adapters.cli.servers import Server, start_one, stop_one
from adapters.container.health import PORTS as CONTAINER_PORTS
from adapters.dashboard import serve as serve_dashboard
from tests.waiting import wait_until

BUDGET_BUDDY_PORTS = {8765, 8766}

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="process groups are POSIX only")

HTTP = (
    "import http.server, signal, sys\n"
    "s = http.server.HTTPServer(('127.0.0.1', {port}), http.server.BaseHTTPRequestHandler)\n"
    "signal.signal(signal.SIGTERM, {on_term})\n"
    "s.serve_forever()\n"
)
GRACEFUL = "lambda *a: sys.exit(0)"
STUBBORN = "signal.SIG_IGN"


@dataclass(frozen=True)
class Script(Server):
    """A stand-in server: a tiny Python program instead of ``ocr-reader``."""

    code: str = ""

    def argv(self, out: Path) -> list[str]:
        return [sys.executable, "-c", self.code]


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def http_server(name: str, on_term: str = GRACEFUL) -> Script:
    port = free_port()
    return Script(name, port, (), HTTP.format(port=port, on_term=on_term))


def mode(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


@pytest.mark.req("REQ-21")
def test_start_writes_private_pid_and_log_and_stop_is_graceful(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    srv = http_server("fake")
    assert start_one(srv, tmp_path, timeout=10)
    pid_file = tmp_path / "run" / "fake.pid"
    assert mode(pid_file) == 0o600
    assert mode(tmp_path / "run" / "fake.log") == 0o600
    assert servers._port_open(srv.port)

    assert start_one(srv, tmp_path)  # second start is a no-op
    assert "already running" in capsys.readouterr().out

    stop_one(srv, tmp_path, grace=5)
    out = capsys.readouterr().out
    assert "stopped" in out
    assert "killed" not in out
    assert not pid_file.exists()
    assert not servers._port_open(srv.port)


@pytest.mark.req("REQ-21")
def test_stop_kills_a_server_that_ignores_sigterm(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    srv = http_server("stubborn", STUBBORN)
    assert start_one(srv, tmp_path, timeout=10)
    stop_one(srv, tmp_path, grace=0.3)
    assert "killed after 0.3s" in capsys.readouterr().out
    assert servers._read_pid(tmp_path, "stubborn") is None


@pytest.mark.req("REQ-21")
def test_a_server_that_exits_at_once_reports_its_log(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    srv = Script("crash", free_port(), (), "import sys; print('boom: bad config'); sys.exit(3)")
    assert not start_one(srv, tmp_path, timeout=10)
    out = capsys.readouterr().out
    assert "did not start" in out
    assert "boom: bad config" in out
    assert not (tmp_path / "run" / "crash.pid").exists()


@pytest.mark.req("REQ-21")
def test_a_taken_port_is_refused_and_its_holder_is_named(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        sock.listen()
        srv = Script("busy", sock.getsockname()[1], (), "")
        assert not start_one(srv, tmp_path, take_over=True)  # it is no ocr-reader: never stopped
    out = capsys.readouterr().out
    assert f"pid {os.getpid()}" in out
    assert "never stops a program that is not its own" in out


@pytest.mark.req("REQ-21")
def test_stale_or_bad_pid_file_reads_as_stopped(tmp_path: Path):
    run = tmp_path / "run"
    run.mkdir()
    (run / "gone.pid").write_text("999999")
    (run / "junk.pid").write_text("not a pid")
    assert servers._read_pid(tmp_path, "gone") is None
    assert servers._read_pid(tmp_path, "junk") is None
    assert not (run / "gone.pid").exists()
    assert not (run / "junk.pid").exists()


@pytest.mark.req("REQ-21")
def test_dash_stops_gracefully_on_sigterm(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    port = free_port()
    dash = Server("dash", port, ("dash", "--db", "{out}/ocr-reader.db", "--port", str(port)))
    assert start_one(dash, tmp_path, timeout=20)
    stop_one(dash, tmp_path, grace=5)
    assert "killed" not in capsys.readouterr().out
    assert not servers._port_open(port)


@pytest.mark.req("REQ-21")
def test_no_default_port_belongs_to_budget_buddy():
    """A page Budget Buddy saved in the browser answers for its ports, whatever server runs there."""
    ports = {
        "dash command": inspect.signature(dash).parameters["port"].default,
        "dash server": inspect.signature(serve_dashboard).parameters["port"].default,
        **{name: server.port for name, server in servers.SERVERS.items()},
        **{f"{name} argument": int(server.args[-1]) for name, server in servers.SERVERS.items()},
    }
    assert not BUDGET_BUDDY_PORTS & set(ports.values()), ports
    assert ports["dash command"] == ports["dash server"] == ports["dash"] == ports["dash argument"]
    assert ports["dash"] not in CONTAINER_PORTS.values()  # host and container dashboards run side by side


@pytest.mark.req("REQ-21")
def test_servers_bind_loopback_only():
    assert servers.HOST == "127.0.0.1"
    for srv in servers.SERVERS.values():
        if "--host" in srv.args:
            assert srv.args[srv.args.index("--host") + 1] == "127.0.0.1"
    assert set(servers.SERVERS) == {"api", "mcp", "dash"}


@pytest.mark.req("REQ-21")
def test_cli_status_and_unknown_name(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    off = {name: Script(name, free_port(), (), "") for name in ("api", "mcp", "dash")}
    monkeypatch.setattr(servers, "SERVERS", off)  # this computer may serve on the real ports
    runner = CliRunner()
    result = runner.invoke(app, ["servers", "status", "--out", str(tmp_path)])
    assert result.exit_code == 0, result.output
    assert result.output.count("stopped") == 3
    result = runner.invoke(app, ["servers", "stop", "nope", "--out", str(tmp_path)])
    assert result.exit_code == 2
    result = runner.invoke(app, ["servers", "stop", "--out", str(tmp_path)])
    assert result.exit_code == 0
    assert result.output.count("not running") == 3


@pytest.mark.req("REQ-21")
def test_cli_start_and_restart_report_failure(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    crash = Script("api", free_port(), (), "import sys; sys.exit(1)")
    monkeypatch.setattr(servers, "SERVERS", {"api": crash})
    runner = CliRunner()
    assert runner.invoke(app, ["servers", "start", "--out", str(tmp_path)]).exit_code == 1
    assert runner.invoke(app, ["servers", "restart", "api", "--out", str(tmp_path)]).exit_code == 1


# ------------------------------------------------------------------ a server that is off, or a port held by another


def dash_server(port: int) -> Server:
    return Server("dash", port, ("dash", "--db", "{out}/ocr-reader.db", "--port", str(port)))


def wait_closed(port: int) -> None:
    wait_until(lambda: not servers._port_open(port), 5)


@pytest.mark.req("REQ-21")
def test_restart_starts_a_server_that_ended_by_itself_and_keeps_its_log(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    srv = http_server("api")
    monkeypatch.setattr(servers, "SERVERS", {"api": srv})
    assert start_one(srv, tmp_path, timeout=10)
    pid = servers._read_pid(tmp_path, "api")
    assert pid
    (tmp_path / "run" / "api.log").write_text("why it ended")
    os.killpg(pid, 9)
    wait_closed(srv.port)
    assert servers.state_of(srv, tmp_path)["state"] == "ended by itself"
    assert servers.state_of(srv, tmp_path)["state"] == "ended by itself"  # a look changes nothing

    result = CliRunner().invoke(app, ["servers", "restart", "--out", str(tmp_path)])
    assert result.exit_code == 0, result.output
    capsys.readouterr()
    assert servers.state_of(srv, tmp_path)["state"] == "running"
    assert (tmp_path / "run" / "api.log.1").read_text() == "why it ended"
    stop_one(srv, tmp_path, grace=5)
    assert servers.state_of(srv, tmp_path)["state"] == "stopped"


@pytest.mark.req("REQ-21")
def test_stop_forgets_that_a_server_had_ended(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    (tmp_path / "run").mkdir()
    (tmp_path / "run" / "x.pid").write_text("999999")
    stop_one(Script("x", free_port(), (), ""), tmp_path)
    assert "had ended by itself" in capsys.readouterr().out
    stop_one(Script("x", free_port(), (), ""), tmp_path)
    assert "had ended" not in capsys.readouterr().out


@pytest.mark.req("REQ-21")
def test_a_server_of_another_folder_is_named_and_taken_over_only_when_asked(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    srv = dash_server(free_port())
    assert start_one(srv, tmp_path / "theirs", timeout=20)
    capsys.readouterr()
    state = servers.state_of(srv, tmp_path / "ours")
    assert state["state"] == f"held by {OCR_READER}"
    assert f"ocr-reader of {os.getcwd()}" in str(state["detail"])

    assert not start_one(srv, tmp_path / "ours")
    assert "--take-over" in capsys.readouterr().out
    assert servers._read_pid(tmp_path / "theirs", "dash")

    assert start_one(srv, tmp_path / "ours", timeout=20, take_over=True)
    assert "stopped an ocr-reader of" in capsys.readouterr().out
    assert servers.state_of(srv, tmp_path / "ours")["state"] == "running"
    stop_one(srv, tmp_path / "ours", grace=5)


@pytest.mark.req("REQ-21")
def test_another_holder_is_never_signalled(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    sent: list[int] = []
    monkeypatch.setattr(port_owner.os, "kill", lambda pid, sig: sent.append(pid))
    other = Owner(OTHER, os.getpid())
    changed = Owner(OCR_READER, os.getpid(), folder="x")  # by now the port is held by something else
    monkeypatch.setattr(port_owner, "owner_of", lambda name, port: other)
    assert not port_owner.take_over(other, "api", 1, 0)
    assert not port_owner.take_over(changed, "api", 1, 0)
    assert not port_owner.take_over(Owner(DOCKER, os.getpid(), container="c"), "api", 1, 0)
    assert sent == []


@pytest.mark.req("REQ-21")
def test_a_server_that_does_not_stop_is_not_killed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    srv = http_server("api", STUBBORN)
    proc = subprocess.Popen([sys.executable, "-c", srv.code])  # noqa: S603  # fixed test program
    try:
        assert wait_until(lambda: servers._port_open(srv.port), 10)
        monkeypatch.setattr(port_owner, "_is_server", lambda command, name: True)
        monkeypatch.setattr(servers, "STOP_GRACE", 0.3)
        assert not start_one(srv, tmp_path, take_over=True)
        assert "was not killed" in capsys.readouterr().out
        assert proc.poll() is None
    finally:
        proc.kill()
        proc.wait()


@pytest.mark.req("REQ-21")
@pytest.mark.parametrize(
    ("command", "name", "expected"),
    [
        ("/x/.venv/bin/python /x/.venv/bin/ocr-reader dash --db a", "dash", True),
        ("/x/bin/python3.12 -c from adapters.cli.app import main; main() serve-api --host 127.0.0.1", "api", True),
        ("/x/.venv/bin/python /x/.venv/bin/ocr-reader dash --db a", "api", False),
        ("/x/.venv/bin/python /x/.venv/bin/ocr-reader parse dash", "dash", False),
        ("vim /x/ocr-reader/serve-api", "api", False),
        ("/usr/bin/python evil.py /x/ocr-reader dash", "dash", False),
        ("", "dash", False),
    ],
)
def test_only_the_same_ocr_reader_server_counts_as_one(command: str, name: str, expected: bool):
    assert port_owner._is_server(command, name) is expected


@pytest.mark.req("REQ-21")
def test_a_container_is_named_with_both_commands(monkeypatch: pytest.MonkeyPatch):
    answers = {"lsof": "p1\n", "ps": "/Applications/Docker.app/x/com.docker.backend services", "docker": "o-edge-1\n"}
    monkeypatch.setattr(port_owner, "_run", lambda *argv: answers[argv[0]])
    owner = port_owner.owner_of("api", 8000)
    assert (owner.kind, owner.container) == (DOCKER, "o-edge-1")
    assert "docker compose restart api" in owner.advice("api")
    assert "docker compose up -d --build --wait" in owner.advice("api")
    answers["docker"] = ""  # a container that is not ours, or Docker does not answer
    assert (port_owner.owner_of("api", 8000).kind, port_owner.owner_of("api", 8000).program) == (
        OTHER, "com.docker.backend",
    )  # fmt: skip


@pytest.mark.req("REQ-21")
def test_no_lookup_tool_is_an_unknown_holder(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(port_owner.shutil, "which", lambda name: "/nonexistent/tool")
    owner = port_owner.owner_of("api", 8000)
    assert (owner.kind, owner.text()) == (OTHER, "another process (unknown)")


@pytest.mark.req("REQ-21")
def test_status_as_json(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(servers, "SERVERS", {"api": Script("api", free_port(), (), "")})
    result = CliRunner().invoke(app, ["servers", "status", "--json", "--out", str(tmp_path)])
    (row,) = json.loads(result.output)
    assert (row["server"], row["pid"], row["state"], row["detail"]) == ("api", None, "stopped", "")
