from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType
from typing import Any
from urllib.parse import urlparse

import yaml

ROOT = Path(__file__).resolve().parents[3]
MODELS_FILE = ROOT / "docs" / "compliance" / "models.yaml"
DIGEST_FILES = (ROOT / "tests" / "synthetic_digests.json", ROOT / "tests" / "corpus" / "MANIFEST.json")
EVAL_USE = "eval"


@dataclass(frozen=True)
class EvalRoute:
    name: str
    base_url: str
    host: str
    key_env: str
    provider: Mapping[str, Any] = field(default_factory=lambda: MappingProxyType({}))
    models: frozenset[str] = frozenset()


@dataclass(frozen=True)
class EvalSetup:
    routes: tuple[EvalRoute, ...] = ()
    digests: frozenset[str] = frozenset()
    transport: Any = None


def _read(path: Path) -> Any:
    if not path.is_file():
        return {}
    text = path.read_text(encoding="utf-8")
    return (json.loads(text) if path.suffix == ".json" else yaml.safe_load(text)) or {}


def _route(name: str, route: Mapping[str, Any], models: Mapping[str, Any], base_url: str | None) -> EvalRoute:
    listed = str(route.get("base_url", ""))
    ids = frozenset(str(m["id"]) for m in models.values() if m.get("route") == name)
    return EvalRoute(
        name=name,
        base_url=base_url or listed,
        host=(urlparse(listed).hostname or "").lower(),
        key_env=str(route.get("key_env", "")),
        provider=MappingProxyType(dict(route.get("provider") or {})),
        models=ids,
    )


def load_routes(path: Path = MODELS_FILE, *, base_url: str | None = None) -> tuple[EvalRoute, ...]:
    data = _read(path)
    routes, models = data.get("routes") or {}, data.get("models") or {}
    chosen = sorted(name for name, route in routes.items() if route.get("use") == EVAL_USE)
    return tuple(_route(name, routes[name], models, base_url) for name in chosen)


def _digest(entry: Any) -> str:
    return str(entry.get("sha256", "") if isinstance(entry, Mapping) else entry).lower()


def load_digests(paths: Iterable[Path] = DIGEST_FILES) -> frozenset[str]:
    entries = [entry for path in paths for entry in (_read(path).get("files") or {}).values()]
    return frozenset(digest for entry in entries if (digest := _digest(entry)))


def load_eval_setup(base_url: str | None = None) -> EvalSetup:
    return EvalSetup(routes=load_routes(base_url=base_url), digests=load_digests())
