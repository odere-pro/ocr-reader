"""Loads docs/compliance/models.yaml and checks it against the code defaults, so a model name cannot drift."""

from __future__ import annotations

from pathlib import Path
from urllib.parse import urlparse

import yaml

from adapters.models import DEFAULT_ALLOWED_HOSTS, DEFAULT_URLS
from application.settings import DEFAULT_MODEL

ROLES = {"vision", "identify_bank", "draft_recipe"}


def load(path: Path) -> dict:
    """The parsed model list. Raises ValueError when it differs from the code defaults."""
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    models, routes, roles = data["models"], data["routes"], data["roles"]
    ids = {m["id"] for m in models.values()}
    if ids != {DEFAULT_MODEL}:
        raise ValueError(f"models.yaml lists {sorted(ids)}, the code default is {DEFAULT_MODEL}")
    for name, route in routes.items():
        host = urlparse(route["base_url"]).hostname
        if host not in DEFAULT_ALLOWED_HOSTS:
            raise ValueError(f"route {name} is not on a loopback host")
    if {r["base_url"] for r in routes.values()} != {DEFAULT_URLS["ollama"]}:
        raise ValueError("models.yaml routes differ from the default Ollama address")
    if {use for role in roles.values() for use in role["uses"]} != ROLES:
        raise ValueError("models.yaml roles do not cover every model call role")
    return data
