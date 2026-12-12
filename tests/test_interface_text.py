import asyncio
import json
import os
from pathlib import Path
from typing import Any

import pytest
import typer.main

from adapters.api.app import create_app
from adapters.cli.app import app as cli_app
from adapters.mcp.core import create_server

SNAP = Path(__file__).parent / "snapshots"
CHANGED = "{} text changed. If intended, rerun with UPDATE_SNAPSHOTS=1 and review the diff."


def _saved_and_now(name: str, value: Any) -> tuple[str, str]:
    path = SNAP / f"{name}.json"
    text = json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    if os.environ.get("UPDATE_SNAPSHOTS"):
        path.write_text(text, encoding="utf-8")
    assert path.exists(), f"no snapshot {path.name}: write it with UPDATE_SNAPSHOTS=1"
    return path.read_text(encoding="utf-8"), text


async def _mcp_lists() -> dict[str, list[dict[str, Any]]]:
    server = create_server(service_factory=lambda: None)  # type: ignore[arg-type]
    return {
        "tools": [t.model_dump(mode="json") for t in await server.list_tools()],
        "resources": [r.model_dump(mode="json") for r in await server.list_resources()],
        "templates": [r.model_dump(mode="json") for r in await server.list_resource_templates()],
        "prompts": [p.model_dump(mode="json") for p in await server.list_prompts()],
    }


def _cli_text(command: Any, path: str, found: dict[str, Any]) -> dict[str, Any]:
    params = [[p.name, getattr(p, "help", None)] for p in command.params]
    found[path] = {"help": command.help, "short_help": command.short_help, "params": params}
    for name, sub in getattr(command, "commands", {}).items():
        _cli_text(sub, f"{path} {name}", found)
    return found


@pytest.mark.req("REQ-15")
def test_openapi_text_is_stable() -> None:
    saved, now = _saved_and_now("openapi", create_app(service_factory=lambda: None).openapi())  # type: ignore[arg-type]
    assert saved == now, CHANGED.format("OpenAPI")


@pytest.mark.req("REQ-18")
def test_mcp_tool_and_resource_text_is_stable() -> None:
    saved, now = _saved_and_now("mcp", asyncio.run(_mcp_lists()))
    assert saved == now, CHANGED.format("MCP")


@pytest.mark.req("REQ-16")
def test_cli_help_text_is_stable() -> None:
    saved, now = _saved_and_now("cli", _cli_text(typer.main.get_command(cli_app), "ocr-reader", {}))
    assert saved == now, CHANGED.format("CLI help")
