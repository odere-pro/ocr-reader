"""``share-runs`` and ``parse --share-run``: send run metadata to the server of this computer (``POST /v1/runs``), so
one dashboard shows the runs of the containers and of the host.

Opt-in. What another process on that port could read is names, counts, codes and times: the same fields a container
may store (``adapters.telemetry.private``), and no hash of the file.
"""

from __future__ import annotations

import http.client
import json
import os
from pathlib import Path
from typing import Annotated, Any

import typer
from rich.text import Text

from adapters.cli.options import OutOpt, err_console

cli = typer.Typer()

HOST = "127.0.0.1"
DEFAULT_PORT = "8000"
SEND_S = 2.0
STORED, KNOWN = 201, 200

ShareOpt = Annotated[
    bool,
    typer.Option(
        "--share-run/--no-share-run",
        envvar="OCR_READER_SHARE_RUN",
        help="Show this run on the container dashboard too. No document content is sent.",
    ),
]


class NotShared(Exception):
    """The run is only not shown; its result is not touched."""


def shareable(meta: dict[str, Any]) -> dict[str, Any]:
    from adapters.telemetry.private import without_content

    kept = without_content(meta)
    return kept | {"idempotency_key": "", "input": kept["input"] | {"sha256": ""}}


def send(meta: dict[str, Any]) -> bool:
    """False when the server knows the run. A fixed loopback address, no proxy and no redirect."""
    port = os.environ.get("OCR_READER_API_PORT", DEFAULT_PORT)
    if not (port.isascii() and port.isdecimal() and 0 < int(port) < 65536):
        raise NotShared("OCR_READER_API_PORT is no port number")
    connection = http.client.HTTPConnection(HOST, int(port), timeout=SEND_S)
    try:
        body = json.dumps(shareable(meta))
        connection.request("POST", "/v1/runs", body=body, headers={"Content-Type": "application/json"})
        status = connection.getresponse().status
    except (OSError, http.client.HTTPException) as exc:
        raise NotShared(f"no server on {HOST}:{port} ({type(exc).__name__})") from exc
    finally:
        connection.close()
    if status not in (STORED, KNOWN):
        raise NotShared(f"the server on {HOST}:{port} answered {status}")
    return status == STORED


def share(meta: dict[str, Any]) -> None:
    """After a parse: a run that cannot be shared is a note, never a failed file."""
    try:
        send(meta)
    except NotShared as exc:
        err_console.print(Text(f"run not shared: {exc}"))


def _runs(log: Path) -> tuple[list[dict[str, Any]], int]:
    """The runs of a ``runs.jsonl``, and how many of its lines hold none."""
    runs: list[dict[str, Any]] = []
    broken = 0
    for line in log.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            run = json.loads(line)
        except (ValueError, RecursionError):
            run = None
        if isinstance(run, dict) and run.get("run_id"):
            runs.append(run)
        else:
            broken += 1
    return runs, broken


@cli.command("share-runs")
def share_runs(out: OutOpt = Path("out")) -> None:
    """Show the earlier runs of this folder on the container dashboard. Exit 1 when one was not shared."""
    log = out / "runs.jsonl"
    if not log.is_file():
        err_console.print(Text(f"no run log: {log}"))
        raise typer.Exit(1)
    runs, broken = _runs(log)
    if broken:
        err_console.print(Text(f"{broken} line(s) not readable"))
    stored = known = 0
    failure: NotShared | None = None
    for run in runs:
        try:
            if send(run):
                stored += 1
            else:
                known += 1
        except NotShared as exc:
            failure = exc
            break
    typer.echo(f"{stored} run(s) shared, {known} known already")
    if failure is not None:
        err_console.print(Text(f"{len(runs) - stored - known} run(s) not shared: {failure}"))
    if failure is not None or broken:
        raise typer.Exit(1)
