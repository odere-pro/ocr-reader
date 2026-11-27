"""Which model names stand for a model on this computer. Ollama's local server sends the prompts of a name with a
``:cloud`` or ``-cloud`` tag to Ollama's own servers, so no loopback check sees them leave. Pure.
"""

from __future__ import annotations

from typing import Annotated

from pydantic import AfterValidator

from domain.errors import ConfigurationError


def is_cloud_model(name: str) -> bool:
    """Ollama's own rule: the text after the last colon, in any case and with any space around it."""
    _, colon, rest = name.rpartition(":")
    tag = rest.strip().lower()
    return bool(colon) and (tag == "cloud" or (tag.endswith("-cloud") and "/" not in tag))


def require_local_model(name: str) -> str:
    if is_cloud_model(name):
        raise ConfigurationError(f"model {name!r} runs on Ollama's servers: name a model that runs on this computer")
    return name


LocalModelName = Annotated[str, AfterValidator(require_local_model)]
