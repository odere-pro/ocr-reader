"""What an interface may show of a run: no host path in its metadata or in its error message."""

from __future__ import annotations

import re
from typing import Any

PRIVATE_ERROR_CODES = ("internal", "storage_error", "untrusted_server")
_START = r"(?:file://)?(?:~?/|[A-Za-z]:[\\/]|\\\\)"
"""An absolute path in quotes, or bare up to the next delimiter. A space stays inside a quoted path only. A URL, a date
or "a/b" is not a path."""
_CHAR = r"""[^\s'",;:)\]]"""
_PATH = re.compile(
    rf"""(['"])({_START}(?:(?!\1).)+)\1"""
    rf"""|(?<![\w/.~])(?!(?<=:)//)({_START}{_CHAR}+(?:(?: (?:(?!/){_CHAR})+){{1,3}}/{_CHAR}*)*)"""
)
_MODEL_ROUTES = ("/api/", "/v1/")
"""Routes of the model server, not of the host."""


def _last_part(match: re.Match[str]) -> str:
    quote, path = match[1] or "", match[2] or match[3]
    parts = [p for p in re.split(r"[\\/]", path) if p]
    if len(parts) < 2 or (path.startswith(_MODEL_ROUTES) and ".." not in parts):
        return match[0]
    return f"{quote}{parts[-1]}{quote}"


def without_paths(message: str) -> str:
    """``message`` with every host path cut to its last part: what a stored run may say of an error."""
    return _PATH.sub(_last_part, message)


def public_error(code: str | None, message: str | None) -> str:
    """A failed run's message for a response; codes whose text can quote a host path get a plain sentence."""
    return message if message and code not in PRIVATE_ERROR_CODES else "The run failed."


def public_metadata(meta: Any) -> Any:
    """Run metadata for a response: no recipe folder, no path of the model server process, no path in the error."""
    if not isinstance(meta, dict):
        return meta
    out = dict(meta)
    if isinstance(recipe := meta.get("recipe"), dict):
        out["recipe"] = {k: v for k, v in recipe.items() if k != "location"}
    environment = meta.get("environment")
    if isinstance(environment, dict) and isinstance(owner := environment.get("model_server"), str):
        out["environment"] = environment | {"model_server": owner.rsplit("/", 1)[-1]}
    if meta.get("error"):
        out["error"] = public_error(meta.get("error_code"), meta["error"])
    return out
