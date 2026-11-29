"""Model adapters: HTTP clients for local model servers + ``VisionOCR`` / ``LanguageModel`` ports."""

from __future__ import annotations

from typing import Literal

import httpx

from adapters.models.http import DEFAULT_ALLOWED_HOSTS, Provider, ProviderError, VisionResult
from adapters.models.ollama import OllamaProvider
from adapters.models.openai_compat import OpenAICompatProvider

DEFAULT_URLS = {"ollama": "http://127.0.0.1:11434", "openai": "http://127.0.0.1:1234"}

__all__ = [
    "DEFAULT_ALLOWED_HOSTS",
    "DEFAULT_URLS",
    "OllamaProvider",
    "OpenAICompatProvider",
    "Provider",
    "ProviderError",
    "VisionResult",
    "make_client",
]  # fmt: skip


def make_client(
    provider: Literal["ollama", "openai"] = "ollama",
    base_url: str | None = None,
    *,
    timeout: float = 120.0,
    temperature: float = 0.0,
    num_ctx: int = 8192,
    max_tokens: int = 4096,
    keep_alive: str = "5m",
    think: bool | None = False,
    allowed_hosts: tuple[str, ...] = DEFAULT_ALLOWED_HOSTS,
    client: httpx.Client | None = None,
) -> Provider:
    """HTTP client for a model server on this machine (loopback is enforced by the client)."""
    url = base_url or DEFAULT_URLS[provider]
    if provider == "ollama":
        return OllamaProvider(url, timeout=timeout, temperature=temperature, num_ctx=num_ctx, max_tokens=max_tokens,
                              keep_alive=keep_alive, think=think, allowed_hosts=allowed_hosts,
                              client=client)  # fmt: skip
    if provider == "openai":
        return OpenAICompatProvider(
            url,
            timeout=timeout,
            temperature=temperature,
            max_tokens=max_tokens,
            allowed_hosts=allowed_hosts,
            client=client,
        )
    raise ValueError(f"Unknown provider {provider!r}")
