"""The request pins sampling, so the penalties of a Modelfile (for example presence_penalty 1.5) never reach
repeated ledger tokens. One model name can deliver two builds, and the benchmark rejected the second kind (see
docs/models.md). A non-thinking model rejects the ``think`` flag, so the client retries once without it."""

from __future__ import annotations

import base64
from dataclasses import dataclass
from typing import Any, Literal

from adapters.models.http import DEFAULT_ALLOWED_HOSTS, HttpProvider, ProviderError, VisionResult

SAMPLING_PINS: dict[str, float | int] = {
    "presence_penalty": 0,
    "frequency_penalty": 0,
    "repeat_penalty": 1.0,
    "seed": 0,
}
MEASURED_BUILD = ("gguf", "Q4_K_M")
REJECTED_BUILDS = ("nvfp4", "mlx", "safetensors")


class OllamaProvider(HttpProvider):
    name = "ollama"

    def __init__(
        self,
        base_url: str,
        *,
        timeout: float,
        temperature: float,
        num_ctx: int,
        max_tokens: int,
        keep_alive: str,
        think: bool | None,
        allowed_hosts: tuple[str, ...] = DEFAULT_ALLOWED_HOSTS,
        transport: Any = None,
        client: Any = None,
    ) -> None:
        super().__init__(base_url, timeout, allowed_hosts=allowed_hosts, transport=transport, client=client)
        self.last_usage: tuple[int, int] = (0, 0)
        self.options = {
            "temperature": temperature,
            "num_ctx": num_ctx,
            "num_predict": max_tokens,
            **SAMPLING_PINS,
        }
        self.keep_alive = keep_alive
        self.think = think

    def vision(self, *, model: str, prompt: str, image_png: bytes, system: str | None = None) -> VisionResult:
        self._require_local(model)
        messages: list[dict[str, Any]] = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt, "images": [base64.b64encode(image_png).decode()]})
        body: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "stream": False,
            "keep_alive": self.keep_alive,
            "options": self.options,
        }
        if self.think is not None:
            body["think"] = self.think
        try:
            data = self._request("POST", "/api/chat", body)
        except ProviderError as exc:
            if "think" not in body or "thinking" not in str(exc).lower():
                raise
            body.pop("think")
            data = self._request("POST", "/api/chat", body)
        text = (data.get("message") or {}).get("content", "")
        return VisionResult(
            text=text,
            truncated=data.get("done_reason") == "length",
            prompt_tokens=int(data.get("prompt_eval_count") or 0),
            completion_tokens=int(data.get("eval_count") or 0),
        )

    def complete_json(self, *, model: str, system: str, prompt: str, schema: dict[str, Any]) -> dict[str, Any]:
        """Text-only call whose output is constrained to ``schema`` (Ollama structured outputs)."""
        self._require_local(model)
        body: dict[str, Any] = {
            "model": model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
            "stream": False,
            "format": schema,
            "keep_alive": self.keep_alive,
            "options": {**self.options, "temperature": 0},
        }
        if self.think is not None:
            body["think"] = self.think
        try:
            data = self._request("POST", "/api/chat", body)
        except ProviderError as exc:
            if "think" not in body or "thinking" not in str(exc).lower():
                raise
            body.pop("think")
            data = self._request("POST", "/api/chat", body)
        self.last_usage = (int(data.get("prompt_eval_count") or 0), int(data.get("eval_count") or 0))
        return _parse_json((data.get("message") or {}).get("content", ""))

    def version(self) -> str | None:
        try:
            return self._request("GET", "/api/version").get("version")
        except ProviderError:
            return None

    def list_models(self) -> list[str]:
        return [m["name"] for m in self._request("GET", "/api/tags").get("models", [])]

    def build(self, model: str) -> ModelBuild:
        """What the model's name stands for on this server; empty fields when an older Ollama does not say."""
        try:
            data: Any = self._request("POST", "/api/show", {"model": model})
        except ProviderError:
            return ModelBuild()
        details = data.get("details") if isinstance(data, dict) else None
        if not isinstance(details, dict):
            return ModelBuild()
        return ModelBuild(_shown(details.get("format")), _shown(details.get("quantization_level")))


@dataclass(frozen=True)
class ModelBuild:
    format: str = ""
    quantization: str = ""

    def __str__(self) -> str:
        return f"{self.format or '?'} {self.quantization or '?'}"

    def verdict(self, *, default_model: bool) -> Literal["ok", "rejected", "unmeasured", "unknown"]:
        """Any model in the rejected build is named; a quantization is compared for the default model only."""
        if any(mark in str(self).lower() for mark in REJECTED_BUILDS):
            return "rejected"
        if not self.format or not self.quantization:
            return "unknown"
        if default_model and (self.format.lower(), self.quantization.upper()) != MEASURED_BUILD:
            return "unmeasured"
        return "ok"


def _shown(value: Any) -> str:
    return "".join(ch for ch in value if ch.isprintable())[:40] if isinstance(value, str) else ""


def _parse_json(text: str) -> dict[str, Any]:
    """Model JSON, repaired when it is almost valid (cut off, a stray quote, trailing markdown)."""
    import json
    import re

    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    try:
        value = json.loads(text)
    except json.JSONDecodeError:
        value = repair_json(text)
        if value is None:
            raise ProviderError(f"model returned invalid JSON: {text[:200]!r}") from None
    if not isinstance(value, dict):
        raise ProviderError("model returned JSON that is not an object")
    return value


def repair_json(text: str, max_trim: int = 200) -> Any:
    """Close an object that was cut off or followed by junk: drop trailing characters until the prefix, plus the
    closing quote and braces it needs, parses. Returns None when nothing close to valid JSON is there."""
    import json

    start = text.find("{")
    if start < 0:
        return None
    body = text[start:].replace("\\'", "'")
    for cut in range(len(body), max(0, len(body) - max_trim), -1):
        prefix = body[:cut].rstrip().rstrip(",:")
        candidate = _close_open(prefix)
        try:
            return _strip_junk(json.loads(candidate))
        except json.JSONDecodeError:
            continue
    return None


def _close_open(prefix: str) -> str:
    """``prefix`` plus the closing quote and brackets it still needs."""
    depth: list[str] = []
    in_string = escaped = False
    for ch in prefix:
        if in_string:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
        elif ch == '"':
            in_string = True
        elif ch in "{[":
            depth.append("}" if ch == "{" else "]")
        elif ch in "}]" and depth:
            depth.pop()
    return prefix + ('"' if in_string else "") + "".join(reversed(depth))


def _strip_junk(value: Any) -> Any:
    """A string we had to close ourselves may end in leftovers like ``'}**``."""
    import re

    if isinstance(value, dict):
        return {k: _strip_junk(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_strip_junk(v) for v in value]
    if isinstance(value, str):
        return re.sub(r"[\s'\"}\]*`]+$", "", value)
    return value
