from __future__ import annotations

from typing import Any

import httpx

from ops.gateway.codes import BAD_CONFIG, MODEL_ERROR, MODEL_UNAVAILABLE, TIMEOUT
from ops.gateway.errors import GatewayError
from ops.gateway.ports import Completion, ModelCall

CHAT_PATH = "/v1/chat/completions"


def _count(usage: dict[str, Any], key: str) -> int:
    value = usage.get(key, 0)
    if type(value) is not int or value < 0:
        raise GatewayError(MODEL_ERROR)
    return value


def _completion(response: httpx.Response) -> Completion:
    try:
        body = response.json()
        text = body["choices"][0]["message"]["content"]
        usage = body.get("usage") or {}
    except (ValueError, KeyError, IndexError, TypeError, AttributeError) as exc:
        raise GatewayError(MODEL_ERROR) from exc
    if not isinstance(text, str) or not isinstance(usage, dict):
        raise GatewayError(MODEL_ERROR)
    return Completion(text, _count(usage, "prompt_tokens"), _count(usage, "completion_tokens"))


class HttpModelClient:
    def __init__(self, http: httpx.Client) -> None:
        if http.trust_env or http.follow_redirects:
            raise GatewayError(BAD_CONFIG)
        self._http = http

    def complete(self, call: ModelCall, timeout_s: float) -> Completion:
        headers = {"Authorization": f"Bearer {call.key}"} if call.key else {}
        body = {"model": call.model, "messages": [{"role": "user", "content": call.prompt}], "stream": False}
        url = call.base_url.rstrip("/") + CHAT_PATH
        try:
            response = self._http.post(url, json=body, headers=headers, timeout=timeout_s)
        except httpx.TimeoutException as exc:
            raise GatewayError(TIMEOUT) from exc
        except httpx.HTTPError as exc:
            raise GatewayError(MODEL_UNAVAILABLE) from exc
        if response.status_code >= 400:
            raise GatewayError(MODEL_ERROR)
        return _completion(response)
