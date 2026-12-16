from __future__ import annotations

import threading
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

import yaml

from domain.kernel.errors import ModelNotEvaluated

RECORD = Path(__file__).resolve().parents[3] / "docs" / "compliance" / "models.yaml"


def load_digests(path: Path = RECORD) -> dict[str, str | None]:
    if not path.is_file():
        return {}
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    listed = (data.get("models") or {}).values()
    return {str(m["id"]): m.get("digest") for m in listed if m.get("route") == "ollama"}


def _names(model: str) -> tuple[str, str]:
    return model, f"{model}:latest"


def installed_digest(tags: Mapping[str, Any], model: str) -> str | None:
    names = _names(model)
    return next((m.get("digest") for m in tags.get("models", []) if m.get("name") in names), None)


class DigestGuard:
    def __init__(self, list_tags: Callable[[], Mapping[str, Any]], record: Mapping[str, str | None]) -> None:
        self.list_tags, self.record = list_tags, dict(record)
        self._passed: set[str] = set()
        self._lock = threading.Lock()

    def _expected(self, model: str) -> str | None:
        return next((d for name in _names(model) if (d := self.record.get(name))), None)

    def check(self, model: str) -> None:
        if model in self._passed:
            return
        with self._lock:
            expected = self._expected(model)
            if not expected or installed_digest(self.list_tags(), model) != expected:
                raise ModelNotEvaluated(f"model {model!r} has no eval record for its installed build")
            self._passed.add(model)


def evaluated_digests(cfg: Any, provider: Any) -> DigestGuard | None:
    if cfg.provider != "ollama":
        return None
    record = cfg.model_digests if cfg.model_digests is not None else load_digests()
    return DigestGuard(provider.tags, record)
