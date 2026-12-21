from __future__ import annotations

import re
from pathlib import Path
from typing import get_args
from urllib.parse import urlparse

import yaml

from adapters.models import DEFAULT_ALLOWED_HOSTS, DEFAULT_URLS
from application.ports.settings import DEFAULT_MODEL
from domain.kernel.audit import ModelRole

ROLES = set(get_args(ModelRole))
USES = ("app", "eval")
KEY_NAME = re.compile(r"[A-Z][A-Z0-9_]*")


def load(path: Path) -> dict:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    models, routes, roles = data["models"], data["routes"], data["roles"]
    _check_routes(routes)
    _check_models(models, routes)
    _check_roles(roles, models, routes)
    return data


def _check_routes(routes: dict) -> None:
    for name, route in routes.items():
        use = route.get("use")
        if use not in USES:
            raise ValueError(f"route {name} needs use: app or use: eval")
        (_check_app_route if use == "app" else _check_eval_route)(name, route)
    if {r["base_url"] for r in routes.values() if r["use"] == "app"} != {DEFAULT_URLS["ollama"]}:
        raise ValueError("models.yaml app routes differ from the default Ollama address")


def _check_app_route(name: str, route: dict) -> None:
    if urlparse(route["base_url"]).hostname not in DEFAULT_ALLOWED_HOSTS:
        raise ValueError(f"route {name} is not on a loopback host")


def _check_eval_route(name: str, route: dict) -> None:
    if {k for k in route if "key" in k} - {"key_env"}:
        raise ValueError(f"route {name} only names the key variable in key_env")
    if not KEY_NAME.fullmatch(str(route.get("key_env", ""))):
        raise ValueError(f"route {name} needs key_env with an environment variable name")
    provider = route.get("provider", {})
    if provider.get("zdr") is not True:
        raise ValueError(f"route {name} needs provider zdr: true")
    if provider.get("data_collection") != "deny":
        raise ValueError(f"route {name} needs provider data_collection: deny")


def _check_models(models: dict, routes: dict) -> None:
    for name, model in models.items():
        if model["route"] not in routes:
            raise ValueError(f"model {name} names a route that models.yaml does not define")
        if "digest" not in model or "source" not in model.get("price", {}):
            raise ValueError(f"model {name} needs digest and price")
    ids = {m["id"] for m in models.values() if routes[m["route"]]["use"] == "app"}
    if ids != {DEFAULT_MODEL}:
        raise ValueError(f"models.yaml lists {sorted(ids)} on app routes, the code default is {DEFAULT_MODEL}")


def _check_roles(roles: dict, models: dict, routes: dict) -> None:
    if {use for role in roles.values() for use in role["uses"]} != ROLES:
        raise ValueError("models.yaml roles do not cover every model call role")
    for name, role in roles.items():
        model = models.get(role["primary"])
        if model is None:
            raise ValueError(f"role {name} names a primary model that models.yaml does not define")
        if routes[model["route"]]["use"] != "app" or model["id"] != DEFAULT_MODEL:
            raise ValueError(f"role {name} primary is not the app default {DEFAULT_MODEL}")
