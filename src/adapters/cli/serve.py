"""``serve-api`` and ``serve-mcp``: start the other driving adapters (their extras are imported lazily).

A bad configuration or a root that does not exist ends ``serve`` with an error.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Annotated

import typer

from adapters.cli.options import ConfigOpt, console
from security import is_loopback_host

cli = typer.Typer()


def _require_extra(extra: str, *modules: str) -> None:
    """Exit 2 with the install command when an optional extra's packages are missing (imports stay lazy)."""
    import importlib

    for name in modules:
        try:
            importlib.import_module(name)
        except ImportError as exc:
            msg = f"Missing {name!r}: run  uv sync --extra {extra}  or  pip install 'ocr-reader[{extra}]'"
            console.print(msg, style="red", markup=False)
            raise typer.Exit(2) from exc


@cli.command("serve-api")
def serve_api(
    host: Annotated[str, typer.Option(help="Bind address (loopback only).")] = "127.0.0.1",
    port: Annotated[int, typer.Option(help="Port.")] = 8000,
    config: ConfigOpt = None,
    reload: Annotated[bool, typer.Option(help="Reload on code changes (development).")] = False,
) -> None:
    """HTTP API (needs the api extra): uvicorn on the app factory. OCR_READER_CONFIG may name the config TOML."""
    _require_extra("api", "fastapi", "python_multipart", "uvicorn")
    if not is_loopback_host(host):
        console.print("[red]The API has no authentication: bind to 127.0.0.1 or ::1 and put a gateway in front.[/]")
        raise typer.Exit(2)
    import uvicorn

    if config is not None:
        os.environ["OCR_READER_CONFIG"] = str(config)
    uvicorn.run("adapters.api.app:app_from_env", factory=True, host=host, port=port, reload=reload)


@cli.command("serve-mcp")
def serve_mcp(
    transport: Annotated[str, typer.Option(help="stdio (local agents) or streamable-http (/mcp).")] = "stdio",
    host: Annotated[str, typer.Option(help="streamable-http bind address (loopback only).")] = "127.0.0.1",
    port: Annotated[int, typer.Option(help="streamable-http port.")] = 8090,
    root: Annotated[
        list[Path] | None, typer.Option("--root", help="Folder tools may read file_path inputs from (repeatable).")
    ] = None,
    config: ConfigOpt = None,
) -> None:
    """MCP server (needs the mcp extra). Without --root only base64 content is accepted, never file paths."""
    _require_extra("mcp", "mcp")
    if transport not in ("stdio", "streamable-http"):
        console.print("[red]--transport must be stdio or streamable-http[/]")
        raise typer.Exit(2)
    if transport == "streamable-http" and not is_loopback_host(host):
        console.print("[red]The MCP server has no authentication: bind to 127.0.0.1 or ::1.[/]")
        raise typer.Exit(2)
    from adapters.mcp import core

    try:
        server = core.build_from_env(str(config) if config else None, root or [], host=host, port=port)
    except Exception as exc:
        console.print(f"[red]Cannot start the MCP server:[/] {exc}")
        raise typer.Exit(2) from exc
    core.run_server(server, transport)
