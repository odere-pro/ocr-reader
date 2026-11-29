"""OpenAI-compatible local servers: LM Studio, llama.cpp server, vLLM, MLX servers."""

from __future__ import annotations

import base64
from typing import Any

from adapters.models.http import DEFAULT_ALLOWED_HOSTS, HttpProvider, VisionResult


class OpenAICompatProvider(HttpProvider):
    name = "openai"

    def __init__(
        self,
        base_url: str,
        *,
        timeout: float,
        temperature: float,
        max_tokens: int,
        allowed_hosts: tuple[str, ...] = DEFAULT_ALLOWED_HOSTS,
        transport: Any = None,
        client: Any = None,
    ) -> None:
        super().__init__(base_url, timeout, allowed_hosts=allowed_hosts, transport=transport, client=client)
        self.last_usage: tuple[int, int] = (0, 0)
        self.temperature = temperature
        self.max_tokens = max_tokens

    def vision(self, *, model: str, prompt: str, image_png: bytes, system: str | None = None) -> VisionResult:
        self._require_local(model)
        data_url = "data:image/png;base64," + base64.b64encode(image_png).decode()
        messages: list[dict[str, Any]] = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append(
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": prompt},
                    {"type": "image_url", "image_url": {"url": data_url}},
                ],
            }
        )
        body = {
            "model": model,
            "messages": messages,
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
            "stream": False,
        }
        data = self._request("POST", "/v1/chat/completions", body)
        choice = (data.get("choices") or [{}])[0]
        text = (choice.get("message") or {}).get("content") or ""
        usage = data.get("usage") or {}
        return VisionResult(
            text=text,
            truncated=choice.get("finish_reason") == "length",
            prompt_tokens=int(usage.get("prompt_tokens") or 0),
            completion_tokens=int(usage.get("completion_tokens") or 0),
        )

    def complete_json(self, *, model: str, system: str, prompt: str, schema: dict[str, Any]) -> dict[str, Any]:
        from adapters.models.ollama import _parse_json

        self._require_local(model)
        body = {
            "model": model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
            "temperature": 0,
            "max_tokens": self.max_tokens,
            "response_format": {"type": "json_schema", "json_schema": {"name": "result", "schema": schema}},
            "stream": False,
        }
        data = self._request("POST", "/v1/chat/completions", body)
        choice = (data.get("choices") or [{}])[0]
        usage = data.get("usage") or {}
        self.last_usage = (int(usage.get("prompt_tokens") or 0), int(usage.get("completion_tokens") or 0))
        return _parse_json((choice.get("message") or {}).get("content") or "")

    def version(self) -> str | None:
        return None

    def list_models(self) -> list[str]:
        return [m["id"] for m in self._request("GET", "/v1/models").get("data", [])]
