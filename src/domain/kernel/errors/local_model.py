from __future__ import annotations

from typing import Annotated

from pydantic import AfterValidator

from domain.kernel.errors.errors import ConfigurationError


def is_cloud_model(name: str) -> bool:
    _, colon, rest = name.rpartition(":")
    tag = rest.strip().lower()
    return bool(colon) and (tag == "cloud" or (tag.endswith("-cloud") and "/" not in tag))


def require_local_model(name: str) -> str:
    if is_cloud_model(name):
        raise ConfigurationError(f"model {name!r} runs on Ollama's servers: name a model that runs on this computer")
    return name


LocalModelName = Annotated[str, AfterValidator(require_local_model)]
