from __future__ import annotations

import asyncio
import json
import re
import tempfile
from pathlib import Path
from typing import Any, cast

HOST = "http://127.0.0.1:8000"
SAMPLE = "samples/formats/eurobank_debit_credit.csv"
CHECKED = "samples/formats/eurobank_debit_credit.csv.truth.csv"
SHORT_SAMPLE = "samples/formats/hb_export.csv"
INPUTS = {
    "ocr-reader parse": SHORT_SAMPLE,
    "ocr-reader inspect": SHORT_SAMPLE,
    "ocr-reader validate": f"{SHORT_SAMPLE}.truth.csv",
}
INSPECT = "/v1/statements/inspect"
VALIDATE = "/v1/statements/validate"


def commands(root: Path) -> list[dict[str, str]]:
    titles = dict(re.findall(r"^TITLE_(\w+) := (.+)$", (root / "mk/help.mk").read_text(encoding="utf-8"), re.M))
    text = "\n".join((root / name).read_text(encoding="utf-8") for name in ("Makefile", "mk/help.mk", "mk/run.mk"))
    rows = []
    for target, what in re.findall(r"^([\w-]+(?:\.[\w-]+)?):[^=\n]*## (.+)$", text, re.M):
        group, _, name = target.partition(".")
        if name and group not in titles:
            raise SystemExit(f"mk/help.mk has no title for the group {group}")
        rows.append(
            {
                "name": f"make {group} {name}".strip(),
                "group": group if name else "gate",
                "groupTitle": titles[group] if name else "Check a change",
                "what": what.strip(),
            }
        )
    return sorted(rows, key=lambda row: (row["group"], row["name"]))


def _option(param: Any) -> dict[str, Any]:
    is_option = param.param_type_name == "option"
    default = param.default
    shown = None if default in (None, False, ()) or callable(default) or "Sentinel" in repr(default) else str(default)
    return {
        "name": ", ".join(param.opts) if is_option else param.name,
        "kind": "option" if is_option else "argument",
        "required": bool(param.required),
        "default": shown,
        "what": " ".join((getattr(param, "help", None) or "").split()),
    }


def _call(name: str, params: list[Any]) -> str:
    needs_input = any(param.required for param in params)
    return f"uv run {name} {INPUTS.get(name, '--help')}" if needs_input else f"uv run {name}"


def _walk(command: Any, prefix: str) -> list[dict[str, Any]]:
    rows = []
    for name, sub in sorted((getattr(command, "commands", None) or {}).items()):
        full = f"{prefix} {name}"
        inner = _walk(sub, full)
        what = " ".join((sub.help or "").split())
        rows += inner or [
            {"name": full, "call": _call(full, sub.params), "what": what, "options": [_option(p) for p in sub.params]}
        ]
    return rows


def cli() -> list[dict[str, Any]]:
    import typer.main

    from adapters.cli.app import app

    return _walk(typer.main.get_command(app), "ocr-reader")


def openapi(root: Path) -> list[dict[str, Any]]:
    from adapters.api.app import create_app

    guide = (root / "docs/interfaces.md").read_text(encoding="utf-8")
    words = {(m, p): what for m, p, what in re.findall(r"^\| `([A-Z]+) (/\S+)` \| (.+?) \|$", guide, re.M)}
    rows = []
    for path, methods in create_app(service_factory=lambda: None).openapi()["paths"].items():  # type: ignore[arg-type,return-value]
        for method, operation in methods.items():
            key = (method.upper(), path)
            if key not in words:
                raise SystemExit(f"docs/interfaces.md has no row for {key[0]} {path}")
            codes = sorted(operation["responses"])
            rows.append({"method": key[0], "path": path, "what": words.pop(key), "codes": codes})
    if words:
        raise SystemExit(f"docs/interfaces.md names a route that does not exist: {sorted(words)}")
    return sorted(rows, key=lambda row: (row["path"], row["method"]))


def mcp() -> list[dict[str, Any]]:
    from adapters.mcp.core import create_server

    server = create_server(service_factory=lambda: None)  # type: ignore[arg-type,return-value]
    tools = asyncio.run(server.list_tools())
    rows = [
        {
            "name": tool.name,
            "what": " ".join((tool.description or "").split()).split(". ")[0].rstrip(".") + ".",
            "parameters": sorted(tool.inputSchema.get("properties") or {}),
        }
        for tool in tools
    ]
    return sorted(rows, key=lambda row: row["name"])


def _shown(value: Any) -> str:
    return json.dumps(value, indent=2, ensure_ascii=False)


def examples(root: Path) -> list[dict[str, Any]]:
    from fastapi.testclient import TestClient

    from adapters.api.app import create_app
    from wiring import ReaderConfig, build_service

    data = (root / SAMPLE).read_bytes()
    with tempfile.TemporaryDirectory() as folder:
        place = Path(folder)
        config = ReaderConfig(out_dir=place / "out", run_db=place / "runs.db", events_file=place / "events.jsonl")
        app = create_app(service_factory=lambda: cast(Any, build_service(config)), config=config)
        with TestClient(app, base_url="http://localhost") as client:
            inspected = client.post(INSPECT, files={"file": (Path(SAMPLE).name, data)})
            checked = client.post(VALIDATE, content=(root / CHECKED).read_bytes(), headers={"Content-Type": "text/csv"})
            refused = client.post(INSPECT, files={"file": ("empty.csv", b"")})
    return [
        {
            "id": "inspect",
            "title": "Ask what a file is",
            "call": f"curl -F file=@{SAMPLE} {HOST}{INSPECT}",
            "status": inspected.status_code,
            "answer": _shown(inspected.json()),
        },
        {
            "id": "validate",
            "title": "Check rows that you already have",
            "call": f"curl -H 'Content-Type: text/csv' --data-binary @{CHECKED} {HOST}{VALIDATE}",
            "status": checked.status_code,
            "answer": _shown(checked.json()),
        },
        {
            "id": "refused",
            "title": "Send an empty file",
            "call": f"curl -F 'file=@/dev/null;filename=empty.csv' {HOST}{INSPECT}",
            "status": refused.status_code,
            "answer": _shown(refused.json()),
        },
    ]
