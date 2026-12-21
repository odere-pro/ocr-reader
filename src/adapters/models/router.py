from __future__ import annotations

from collections.abc import Mapping
from typing import Any
from urllib.parse import urlparse

import httpx

from adapters.models.http import (
    CONNECT_TIMEOUT_S,
    ProviderAnswerError,
    ProviderError,
    ProviderTimeout,
    VisionResult,
)
from adapters.models.openai_compat import json_body, text_of, usage_of, vision_body, vision_result
from domain.kernel.errors import ConfigurationError

ROUTER_CHAT_PATH = "/chat/completions"
ROUTER_SCHEME = "https"


class RouterProvider:
    name = "router"

    def __init__(
        self,
        base_url: str,
        *,
        key: str,
        provider: Mapping[str, Any],
        timeout: float,
        max_tokens: int,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        if urlparse(base_url).scheme != ROUTER_SCHEME:
            raise ConfigurationError("the eval route needs an https base URL")
        self.base_url = base_url.rstrip("/")
        self.max_tokens = max_tokens
        self.last_usage: tuple[int, int] = (0, 0)
        self._key, self._provider = key.strip(), dict(provider)
        if not self._key:
            raise ConfigurationError("the eval route needs a key")
        limit = httpx.Timeout(connect=CONNECT_TIMEOUT_S, read=timeout, write=timeout, pool=timeout)
        self._client = httpx.Client(
            base_url=self.base_url, timeout=limit, trust_env=False, follow_redirects=False, transport=transport
        )

    def __repr__(self) -> str:
        return f"RouterProvider(base_url={self.base_url!r})"

    def vision(self, *, model: str, prompt: str, image_png: bytes, system: str | None = None) -> VisionResult:
        return vision_result(
            self._post(vision_body(model, prompt, image_png, system, temperature=0.0, max_tokens=self.max_tokens))
        )

    def complete_json(self, *, model: str, system: str, prompt: str, schema: dict[str, Any]) -> dict[str, Any]:
        from adapters.models.ollama import _parse_json

        data = self._post(json_body(model, system, prompt, schema, max_tokens=self.max_tokens))
        self.last_usage = usage_of(data)
        return _parse_json(text_of(data))

    def _post(self, body: dict[str, Any]) -> dict[str, Any]:
        headers = {"Authorization": f"Bearer {self._key}"}
        try:
            response = self._client.post(ROUTER_CHAT_PATH, json=body | {"provider": self._provider}, headers=headers)
        except httpx.TimeoutException as exc:
            raise ProviderTimeout(f"the eval route timed out: {type(exc).__name__}") from exc
        except httpx.HTTPError as exc:
            raise ProviderError(f"the eval route is unreachable: {type(exc).__name__}") from exc
        if response.status_code >= 400:
            raise ProviderAnswerError(f"the eval route returned {response.status_code}", response.status_code)
        try:
            return response.json()
        except ValueError as exc:
            raise ProviderAnswerError("the eval route returned no JSON", response.status_code) from exc

    def list_models(self) -> list[str]:
        return []

    def runs_remotely(self, model: str) -> bool:
        return True

    def close(self) -> None:
        self._client.close()
