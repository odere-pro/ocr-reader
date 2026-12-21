from __future__ import annotations

import os
from collections.abc import Callable, Iterable, Mapping
from typing import Any

import httpx

TAGS_URL = "http://127.0.0.1:11434/api/tags"
REPLAY = "replay"
ROUTED = "route"
UNKNOWN = "unknown"
SEEN: set[str] = set()
ALLOW_ENV = "EVAL_ALLOW_DIGEST"


def _fetch_tags() -> Mapping[str, Any]:
    return httpx.get(TAGS_URL, timeout=3.0).json()


def model_digest(model: str, fetch: Callable[[], Mapping[str, Any]] = _fetch_tags) -> str:
    if model == REPLAY:
        return REPLAY
    try:
        listed = fetch().get("models", [])
    except (OSError, httpx.HTTPError, ValueError):
        return UNKNOWN
    return next((str(m.get("digest")) for m in listed if m.get("name") == model), UNKNOWN)


def digest_line(seen: Iterable[str], fallback: Callable[[], str]) -> str:
    names = sorted(set(seen))
    if not names:
        return f"Model digest: {fallback()}."
    if len(names) == 1:
        return f"Model digest: {names[0]}."
    return f"Model digests: {', '.join(names)} (changed during the run)."


def allowed_digest() -> str | None:
    return os.environ.get(ALLOW_ENV) or None


def allowed_line(allow: str | None) -> str | None:
    if not allow:
        return None
    return f"Allowed digest: {allow} ({ALLOW_ENV}); copy it to docs/compliance/models.yaml."
