from __future__ import annotations

import re
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import yaml

ROOT = Path(__file__).resolve().parents[4]
RECORD = ROOT / "docs" / "compliance" / "models.yaml"
COMPOSE = ROOT / "compose.yaml"
SOCKET_SETTING = re.compile(r"(OCR_SIDECAR_SOCKET):\s*([^\s,}]+)")
DIGEST_CHARS = 12


def _row(name: str, model: dict[str, Any], routes: dict[str, Any]) -> str:
    route = routes.get(model.get("route"), {})
    host = urlsplit(str(route.get("base_url", ""))).hostname
    digest = model.get("digest")
    shown = f"`{str(digest)[:DIGEST_CHARS]}`" if digest else "none"
    return f"| `{name}` | `{model.get('route')}` | `{route.get('use')}` | `{host}` | `{model.get('id')}` | {shown} |"


def _sockets() -> list[str]:
    if not COMPOSE.is_file():
        return ["- sidecar socket: no `compose.yaml`"]
    found = sorted(set(SOCKET_SETTING.findall(COMPOSE.read_text(encoding="utf-8"))))
    return [f"- `{key}`: `{value}` (`compose.yaml`)" for key, value in found] or ["- sidecar socket: not set"]


def section_models() -> list[str]:
    data = yaml.safe_load(RECORD.read_text(encoding="utf-8")) or {}
    routes = data.get("routes") or {}
    rows = [_row(name, model, routes) for name, model in (data.get("models") or {}).items()]
    head = ["| Model | Route | Use | Host | Id | Digest |", "|---|---|---|---|---|---|"]
    return [f"Source: `{RECORD.relative_to(ROOT)}`", "", *head, *rows, "", *_sockets()]
