"""Who holds a server's port: an ocr-reader of another folder, its Docker container, or something else.

Only looks (``lsof``, ``ps``, ``docker ps``), except ``take_over``, which asks an ocr-reader server to end (SIGTERM).

``PROJECT`` is the Compose project of compose.yaml. A server command line starts with the console script or
with the way ``servers start`` runs it.
"""

from __future__ import annotations

import os
import re
import shutil
import signal
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

LOOKUP_S = 5.0
POLL_S = 0.1
PROJECT = "ocr-reader"
OCR_READER, DOCKER, OTHER = "ocr-reader", "docker", "other"
SUBCOMMANDS = {"api": "serve-api", "mcp": "serve-mcp", "dash": "dash"}
_ENTRY = re.compile(
    r"^\S*python\S*\s+(?:\S*/ocr-reader|-c from adapters\.cli\.app import main; main\(\))\s+(\S+)", re.I
)


@dataclass(frozen=True)
class Owner:
    kind: str
    pid: int | None = None
    program: str = ""
    folder: str = ""
    container: str = ""

    def text(self) -> str:
        """Who it is, for a person."""
        if self.kind == OCR_READER:
            return f"an ocr-reader of {self.folder or 'another folder'} (pid {self.pid})"
        if self.kind == DOCKER:
            return f"Docker ({self.container})"
        return f"another process ({self.program or 'unknown'}" + (f", pid {self.pid})" if self.pid else ")")

    def advice(self, name: str) -> str:
        """What to do about it."""
        if self.kind == OCR_READER:
            return f"stop it and start this one: ocr-reader servers restart {name} --take-over"
        if self.kind == DOCKER:
            return f"same code: docker compose restart {name}; new code: docker compose up -d --build --wait"
        return "stop that program first; ocr-reader never stops a program that is not its own"


def _run(*argv: str) -> str:
    """The output of a lookup; empty when the tool is missing, fails or hangs."""
    program = shutil.which(argv[0]) or (f"/usr/sbin/{argv[0]}" if argv[0] == "lsof" else None)
    if program is None:
        return ""
    try:
        done = subprocess.run(  # noqa: S603  # fixed argv, no shell; the program is resolved above
            [program, *argv[1:]], capture_output=True, text=True, timeout=LOOKUP_S, errors="replace"
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return done.stdout


def _listener(port: int) -> int | None:
    out = _run("lsof", "-nP", f"-iTCP:{port}", "-sTCP:LISTEN", "-Fp")
    return next((int(line[1:]) for line in out.splitlines() if line.startswith("p")), None)


def _is_server(command: str, name: str) -> bool:
    found = _ENTRY.match(command)
    return found is not None and found.group(1) == SUBCOMMANDS.get(name)


def _command(pid: int) -> str:
    return _run("ps", "-ww", "-o", "command=", "-p", str(pid)).strip()


def _folder(pid: int) -> str:
    out = _run("lsof", "-a", "-p", str(pid), "-d", "cwd", "-Fn")
    return next((line[1:] for line in out.splitlines() if line.startswith("n")), "")


def _container(port: int) -> str:
    filters = ("--filter", f"publish={port}", "--filter", f"label=com.docker.compose.project={PROJECT}")
    return next(iter(_run("docker", "ps", *filters, "--format", "{{.Names}}").splitlines()), "")


def owner_of(name: str, port: int) -> Owner:
    """The holder of ``port``, which is known to be in use. ``name`` is the server that wants it."""
    pid = _listener(port)
    command = _command(pid) if pid else ""
    if pid and _is_server(command, name):
        return Owner(OCR_READER, pid, folder=_folder(pid))
    if container := _container(port):
        return Owner(DOCKER, pid, container=container)
    program = command.rsplit("/", 1)[-1].split(" ", 1)[0] if command.startswith("/") else command.split(" ", 1)[0]
    return Owner(OTHER, pid, program=Path(program).name)


def take_over(owner: Owner, name: str, port: int, grace: float) -> bool:
    """Ask an ocr-reader server to end. True once the port's holder is gone. It is never killed: it is not ours."""
    if owner.kind != OCR_READER or owner.pid is None or owner_of(name, port) != owner:
        return False
    try:
        os.kill(owner.pid, signal.SIGTERM)
    except ProcessLookupError:
        return True
    except PermissionError:
        return False
    deadline = time.monotonic() + grace
    while time.monotonic() < deadline:
        if _listener(port) != owner.pid:
            return True
        time.sleep(POLL_S)
    return False
