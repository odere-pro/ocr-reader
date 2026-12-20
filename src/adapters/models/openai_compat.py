from __future__ import annotations

import base64
from typing import Any

from adapters.models.http import DEFAULT_ALLOWED_HOSTS, HttpProvider, VisionResult

CHAT_PATH = "/v1/chat/completions"


def vision_body(
    model: str, prompt: str, image_png: bytes, system: str | None, *, temperature: float, max_tokens: int
) -> dict[str, Any]:
    data_url = "data:image/png;base64," + base64.b64encode(image_png).decode()
    messages: list[dict[str, Any]] = [{"role": "system", "content": system}] if system else []
    content = [{"type": "text", "text": prompt}, {"type": "image_url", "image_url": {"url": data_url}}]
    messages.append({"role": "user", "content": content})
    return {"model": model, "messages": messages, "temperature": temperature, "max_tokens": max_tokens, "stream": False}


def json_body(model: str, system: str, prompt: str, schema: dict[str, Any], *, max_tokens: int) -> dict[str, Any]:
    return {
        "model": model,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
        "temperature": 0,
        "max_tokens": max_tokens,
        "response_format": {"type": "json_schema", "json_schema": {"name": "result", "schema": schema}},
        "stream": False,
    }


def _choice(data: dict[str, Any]) -> dict[str, Any]:
    return (data.get("choices") or [{}])[0]


def usage_of(data: dict[str, Any]) -> tuple[int, int]:
    usage = data.get("usage") or {}
    return int(usage.get("prompt_tokens") or 0), int(usage.get("completion_tokens") or 0)


def text_of(data: dict[str, Any]) -> str:
    return (_choice(data).get("message") or {}).get("content") or ""


def vision_result(data: dict[str, Any]) -> VisionResult:
    prompt_tokens, completion_tokens = usage_of(data)
    return VisionResult(
        text=text_of(data),
        truncated=_choice(data).get("finish_reason") == "length",
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
    )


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
        body = vision_body(model, prompt, image_png, system, temperature=self.temperature, max_tokens=self.max_tokens)
        return vision_result(self._request("POST", CHAT_PATH, body))

    def complete_json(self, *, model: str, system: str, prompt: str, schema: dict[str, Any]) -> dict[str, Any]:
        from adapters.models.ollama import _parse_json

        self._require_local(model)
        data = self._request("POST", CHAT_PATH, json_body(model, system, prompt, schema, max_tokens=self.max_tokens))
        self.last_usage = usage_of(data)
        return _parse_json(text_of(data))

    def version(self) -> str | None:
        return None

    def list_models(self) -> list[str]:
        return [m["id"] for m in self._request("GET", "/v1/models").get("data", [])]
