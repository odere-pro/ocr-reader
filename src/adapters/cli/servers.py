"""``servers start|stop|restart|status``: run the local servers in the background and stop them gracefully.

Each server runs in its own process group. Its pid and log live in ``<out>/run/`` (mode 0600). ``stop`` sends
SIGTERM, waits for the grace period, and only then sends SIGKILL. A port another process holds is never taken from it
unless it is an ocr-reader server and ``--take-over`` is given (``port_owner``).

Ports 8765 and 8766 belong to Budget Buddy and 8770 to the container dashboard, so the dashboard uses 8771.
``START_TIMEOUT`` and ``STOP_GRACE`` are in seconds: the wait for the port to open, and the time between
SIGTERM and SIGKILL. ``{out}`` in ``args`` is replaced with the out folder. ``start`` runs in an earlier
process, so a pid is usually not our child. A child that exited is reaped, because it is not a live server.
The previous log moves to ``.log.1``, so the reason the last server ended stays readable.
"""

from __future__ import annotations

import json
import os
import signal
import socket
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated

import typer
from rich.table import Table as RichTable

from adapters.cli import port_owner
from adapters.cli.options import OutOpt, console

cli = typer.Typer(help="Start, stop and check the local servers (api, mcp, dash).")

HOST = "127.0.0.1"
DASH_PORT = 8771
START_TIMEOUT = 20.0
STOP_GRACE = 10.0
POLL = 0.1
_ENTRY = "from adapters.cli.app import main; main()"


@dataclass(frozen=True)
class Server:
    name: str
    port: int
    args: tuple[str, ...]

    def argv(self, out: Path) -> list[str]:
        return [sys.executable, "-c", _ENTRY, *(a.replace("{out}", str(out)) for a in self.args)]


SERVERS: dict[str, Server] = {
    "api": Server("api", 8000, ("serve-api", "--host", HOST, "--port", "8000")),
    "mcp": Server("mcp", 8090, ("serve-mcp", "--transport", "streamable-http", "--host", HOST, "--port", "8090")),
    "dash": Server("dash", DASH_PORT, ("dash", "--db", "{out}/ocr-reader.db", "--port", str(DASH_PORT))),
}

TakeOverOpt = Annotated[
    bool, typer.Option("--take-over", help="Stop an ocr-reader server of another folder that holds the port.")
]
NamesArg = Annotated[list[str] | None, typer.Argument(help="Servers to act on: api, mcp, dash (default all).")]


def _run_dir(out: Path) -> Path:
    run = out / "run"
    run.mkdir(parents=True, exist_ok=True, mode=0o700)
    return run


def _pid_file(out: Path, name: str) -> Path:
    return _run_dir(out) / f"{name}.pid"


def _alive(pid: int) -> bool:
    """True while ``pid`` runs and still leads its own process group (so a reused pid is not ours)."""
    try:
        if os.waitpid(pid, os.WNOHANG)[0]:
            return False
    except ChildProcessError:
        pass
    try:
        os.kill(pid, 0)
        return os.getpgid(pid) == pid
    except (ProcessLookupError, PermissionError):
        return False


def _ended_by_itself(out: Path, name: str) -> bool:
    """True when a server was started and is gone without a ``stop``: it crashed, or the computer restarted."""
    return _read_pid(out, name) is None and _ended_note(out, name).exists()


def _ended_note(out: Path, name: str) -> Path:
    return _run_dir(out) / f"{name}.ended"


def _read_pid(out: Path, name: str) -> int | None:
    """The pid of a running server, or None. A stale pid file is removed; a note stays that the server ended."""
    path = _pid_file(out, name)
    try:
        pid = int(path.read_text().strip())
    except (FileNotFoundError, ValueError):
        path.unlink(missing_ok=True)
        return None
    if _alive(pid):
        return pid
    path.replace(_ended_note(out, name))
    return None


def _port_open(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.2)
        return sock.connect_ex((HOST, port)) == 0


def _tail(path: Path, lines: int = 15) -> str:
    try:
        return "\n".join(path.read_text(errors="replace").splitlines()[-lines:])
    except FileNotFoundError:
        return ""


def _wait_ready(proc: subprocess.Popen[bytes], port: int, timeout: float) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            return False
        if _port_open(port):
            return True
        time.sleep(POLL)
    return False


def _free_port(server: Server, take_over: bool) -> bool:
    """True when the port can be used. Tells who holds it and what to do; takes it over only when asked."""
    if not _port_open(server.port):
        return True
    owner = port_owner.owner_of(server.name, server.port)
    if take_over and owner.kind == port_owner.OCR_READER:
        if port_owner.take_over(owner, server.name, server.port, STOP_GRACE):
            console.print(f"{server.name}: stopped {owner.text()}", markup=False, soft_wrap=True)
            return True
        console.print(f"{server.name}: {owner.text()} did not stop; it was not killed", markup=False, soft_wrap=True)
        return False
    console.print(f"[red]{server.name}: port {server.port} is taken by[/]", end=" ")
    console.print(f"{owner.text()}\n  {owner.advice(server.name)}", markup=False, soft_wrap=True)
    return False


def start_one(server: Server, out: Path, timeout: float = START_TIMEOUT, *, take_over: bool = False) -> bool:
    """Start ``server`` in the background; True once its port accepts connections."""
    if (pid := _read_pid(out, server.name)) is not None:
        console.print(f"{server.name}: already running (pid {pid}) on http://{HOST}:{server.port}")
        return True
    if not _free_port(server, take_over):
        return False
    log = _run_dir(out) / f"{server.name}.log"
    if log.exists():
        log.replace(log.with_suffix(".log.1"))
    if _ended_by_itself(out, server.name):
        console.print(f"{server.name}: had ended by itself; why is in run/{server.name}.log.1")
        _ended_note(out, server.name).unlink(missing_ok=True)
    fd = os.open(log, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as handle:
        proc = subprocess.Popen(  # noqa: S603  # fixed argv, no shell
            server.argv(out), stdin=subprocess.DEVNULL, stdout=handle, stderr=subprocess.STDOUT, start_new_session=True
        )
    pid_file = _pid_file(out, server.name)
    pid_file.write_text(str(proc.pid))
    pid_file.chmod(0o600)
    if _wait_ready(proc, server.port, timeout):
        console.print(f"{server.name}: started (pid {proc.pid}) on http://{HOST}:{server.port}")
        return True
    stop_pid(proc.pid, grace=1.0)
    proc.wait()
    pid_file.unlink(missing_ok=True)
    console.print(f"[red]{server.name}: did not start; last log lines ({log}):[/]")
    console.print(_tail(log), markup=False)
    return False


def stop_pid(pid: int, grace: float = STOP_GRACE) -> bool:
    """SIGTERM the process group, wait up to ``grace`` seconds, then SIGKILL. True when it stopped on SIGTERM."""
    try:
        os.killpg(pid, signal.SIGTERM)
    except ProcessLookupError:
        return True
    deadline = time.monotonic() + grace
    while time.monotonic() < deadline:
        if not _alive(pid):
            return True
        time.sleep(POLL)
    try:
        os.killpg(pid, signal.SIGKILL)
    except ProcessLookupError:
        return True
    return False


def stop_one(server: Server, out: Path, grace: float = STOP_GRACE) -> None:
    pid = _read_pid(out, server.name)
    if pid is None:
        ended = _ended_by_itself(out, server.name)
        _ended_note(out, server.name).unlink(missing_ok=True)
        console.print(f"{server.name}: not running" + (" (had ended by itself)" if ended else ""))
        return
    graceful = stop_pid(pid, grace)
    _pid_file(out, server.name).unlink(missing_ok=True)
    console.print(f"{server.name}: stopped (pid {pid})" + ("" if graceful else f", killed after {grace:g}s"))


def _pick(names: list[str] | None) -> list[Server]:
    unknown = sorted(set(names or []) - set(SERVERS))
    if unknown:
        console.print(f"[red]Unknown server(s): {', '.join(unknown)}. Choose from: {', '.join(SERVERS)}[/]")
        raise typer.Exit(2)
    return [SERVERS[n] for n in names] if names else list(SERVERS.values())


@cli.command("start")
def start(names: NamesArg = None, out: OutOpt = Path("out"), take_over: TakeOverOpt = False) -> None:
    """Start servers in the background; exit 1 if any did not come up."""
    results = [start_one(s, out, take_over=take_over) for s in _pick(names)]
    raise typer.Exit(0 if all(results) else 1)


@cli.command("stop")
def stop(
    names: NamesArg = None,
    out: OutOpt = Path("out"),
    grace: Annotated[float, typer.Option(help="Seconds between SIGTERM and SIGKILL.")] = STOP_GRACE,
) -> None:
    """Stop servers gracefully: SIGTERM, then SIGKILL after the grace period."""
    for server in reversed(_pick(names)):
        stop_one(server, out, grace)


@cli.command("restart")
def restart(names: NamesArg = None, out: OutOpt = Path("out"), take_over: TakeOverOpt = False) -> None:
    """Stop gracefully what runs, start all: a server that is off is started. Exit 1 if any did not come up."""
    picked = _pick(names)
    for server in reversed(picked):
        if _read_pid(out, server.name) is not None:
            stop_one(server, out)
    results = [start_one(s, out, take_over=take_over) for s in picked]
    raise typer.Exit(0 if all(results) else 1)


def state_of(server: Server, out: Path) -> dict[str, object]:
    """The state of one server: running, starting, stopped, ended by itself, or who else holds its port."""
    ended, pid, is_open = _ended_by_itself(out, server.name), _read_pid(out, server.name), _port_open(server.port)
    row: dict[str, object] = {"server": server.name, "pid": pid, "url": f"http://{HOST}:{server.port}"}
    if pid is not None:
        return row | {"state": "running" if is_open else "starting", "detail": ""}
    if is_open:
        owner = port_owner.owner_of(server.name, server.port)
        detail = f"{owner.text()}; {owner.advice(server.name)}"
        return row | {"state": f"held by {owner.kind}", "detail": detail}
    return row | {"state": "ended by itself" if ended else "stopped", "detail": ""}


@cli.command("status")
def status(
    names: NamesArg = None,
    out: OutOpt = Path("out"),
    as_json: Annotated[bool, typer.Option("--json", help="Print JSON, for scripts and skills.")] = False,
) -> None:
    """Show each server's pid, port and state, and who holds a port that is not ours."""
    rows = [state_of(server, out) for server in _pick(names)]
    if as_json:
        typer.echo(json.dumps(rows, indent=2))
        return
    table = RichTable("server", "pid", "url", "state")
    for row in rows:
        table.add_row(str(row["server"]), str(row["pid"] or ""), str(row["url"]), str(row["state"]))
    console.print(table)
    for row in rows:
        if row["detail"]:
            console.print(f"{row['server']}: {row['detail']}", markup=False, soft_wrap=True)
