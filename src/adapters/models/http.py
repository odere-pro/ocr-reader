"""Provider interface: anything that can turn (image, prompt) into text on localhost.

``MIN_READ_TIMEOUT_S`` is the floor for a call clamped to a job deadline that is about to pass.
``RETRY_BACKOFF_S`` gives two retries. ``NO_SUCH_CALL`` includes 404 for a model that the server does not
have. ``truncated`` is true when the reply hit the maximum token limit.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any, Protocol
from urllib.parse import urlparse

import httpx

from adapters.models.abortable import abortable_transport
from application import job_scope
from domain.errors import ConfigurationError
from domain.local_model import require_local_model
from security import NetworkBlockedError, require_loopback_url

DEFAULT_ALLOWED_HOSTS: tuple[str, ...] = ("127.0.0.1", "::1", "localhost")
CONNECT_TIMEOUT_S = 5.0
MIN_READ_TIMEOUT_S = 0.1
RETRY_BACKOFF_S: tuple[float, ...] = (0.5, 1.5)
RETRY_STATUSES = frozenset({502, 503, 504})
NO_SUCH_CALL = frozenset({404, 405, 501})


class ProviderError(RuntimeError):
    """Model call failed (server down, model missing, bad response)."""


class ProviderTimeout(ProviderError):
    """The server accepted the call but did not answer in time (busy or queued). Not the same as unreachable."""


class ProviderAnswerError(ProviderError):
    """The server answered, but not with what was asked for."""

    def __init__(self, message: str, status: int) -> None:
        super().__init__(message)
        self.status = status


@dataclass(frozen=True)
class VisionResult:
    text: str
    truncated: bool = False
    prompt_tokens: int = 0
    completion_tokens: int = 0


class Provider(Protocol):
    name: str
    base_url: str

    def vision(self, *, model: str, prompt: str, image_png: bytes, system: str | None = None) -> VisionResult: ...

    def list_models(self) -> list[str]: ...

    def runs_remotely(self, model: str) -> bool: ...

    def close(self) -> None: ...


def check_model_host(url: str, allowed_hosts: tuple[str, ...] = DEFAULT_ALLOWED_HOSTS) -> str:
    """Return ``url`` if its host is loopback and in ``allowed_hosts``: the list narrows, it never widens."""
    host = (urlparse(url).hostname or "").lower()
    allowed = {h.strip("[]").lower() for h in allowed_hosts}
    if host not in allowed:
        raise NetworkBlockedError(f"Refusing model endpoint {url!r}: host {host!r} is not in allowed_model_hosts")
    return require_loopback_url(url)


def new_http_client(
    base_url: str, *, timeout: float = 120.0, transport: httpx.BaseTransport | None = None
) -> httpx.Client:
    """The hardened client every provider uses: no env proxies, no redirects. Callers close it."""
    return httpx.Client(
        base_url=base_url.rstrip("/"),
        timeout=_timeout(timeout),
        trust_env=False,
        follow_redirects=False,
        transport=transport or abortable_transport(),
    )


def _timeout(seconds: float) -> httpx.Timeout:
    return httpx.Timeout(connect=CONNECT_TIMEOUT_S, read=seconds, write=seconds, pool=seconds)


def _check_injected_client(client: httpx.Client, base_url: str) -> None:
    """An injected client must be as locked down as ``new_http_client``'s, or the host check proves nothing."""
    if str(client.base_url).rstrip("/") != base_url:
        raise ValueError(f"Injected client base_url {str(client.base_url)!r} does not match provider URL {base_url!r}")
    if client.follow_redirects is not False:
        raise ValueError("Injected client must have follow_redirects=False")
    if client.trust_env is not False:
        raise ValueError("Injected client must have trust_env=False")
    if type(client._transport) is not httpx.HTTPTransport or client._mounts:
        raise ValueError("Injected client must not use a custom transport or mounts")


class HttpProvider:
    """Shared HTTP plumbing. trust_env=False so HTTP(S)_PROXY can never route traffic off-box; redirects are never
    followed so a local port cannot bounce a request to another host. Transient failures are retried twice."""

    name = "http"

    def __init__(
        self,
        base_url: str,
        timeout: float,
        *,
        allowed_hosts: tuple[str, ...] = DEFAULT_ALLOWED_HOSTS,
        transport: httpx.BaseTransport | None = None,
        client: httpx.Client | None = None,
    ) -> None:
        """``client`` shares a pool its owner closes; without one the provider creates and closes its own."""
        self.base_url = check_model_host(base_url, tuple(allowed_hosts)).rstrip("/")
        self._timeout_s = timeout
        self._owns_client = client is None
        if client is not None:
            _check_injected_client(client, self.base_url)
        self._client = client or new_http_client(self.base_url, timeout=timeout, transport=transport)

    def _call_timeout(self) -> httpx.Timeout:
        """The provider's own timeout, cut to what is left of the running job's deadline."""
        left = job_scope.remaining()
        if left is None:
            return _timeout(self._timeout_s)
        return _timeout(min(self._timeout_s, max(MIN_READ_TIMEOUT_S, left)))

    def _send(self, method: str, path: str, json: dict[str, Any] | None) -> httpx.Response:
        for attempt in range(len(RETRY_BACKOFF_S) + 1):
            last = attempt == len(RETRY_BACKOFF_S)
            job_scope.check()
            try:
                response = self._client.request(method, path, json=json, timeout=self._call_timeout())
            except httpx.ConnectError:
                if last:
                    raise
            else:
                if response.status_code not in RETRY_STATUSES or last:
                    return response
            job_scope.check()
            time.sleep(RETRY_BACKOFF_S[attempt])
        raise AssertionError("unreachable")  # pragma: no cover

    def _request(self, method: str, path: str, json: dict[str, Any] | None = None) -> dict[str, Any]:
        try:
            response = self._send(method, path, json)
        except httpx.TimeoutException as exc:
            if not isinstance(exc, httpx.ConnectTimeout):
                raise ProviderTimeout(f"{self.name} at {self.base_url} timed out: {exc or type(exc).__name__}") from exc
            raise ProviderError(f"{self.name} at {self.base_url} unreachable: {exc}") from exc
        except httpx.HTTPError as exc:
            raise ProviderError(f"{self.name} at {self.base_url} unreachable: {exc}") from exc
        if response.status_code >= 400:
            message = f"{self.name} {path} returned {response.status_code}: {response.text[:500]}"
            raise ProviderAnswerError(message, response.status_code)
        try:
            return response.json()
        except ValueError as exc:
            message = f"{self.name} {path} returned non-JSON response"
            raise ProviderAnswerError(message, response.status_code) from exc

    def runs_remotely(self, model: str) -> bool:
        """Does the server hand ``model`` to another one? Any name can be a copy of a cloud model.

        Only Ollama knows the question. It also serves the OpenAI API, so each provider asks."""
        try:
            shown: Any = self._request("POST", "/api/show", {"model": model})
        except ProviderAnswerError as exc:
            if exc.status in NO_SUCH_CALL:
                return False
            raise
        if not isinstance(shown, dict):
            raise ProviderAnswerError(f"{self.name} /api/show returned no object", 200)
        return bool(shown.get("remote_host") or shown.get("remote_model"))

    def _require_local(self, model: str) -> None:
        """Before every request with a document: a model can change under its name at any time."""
        if self.runs_remotely(require_local_model(model)):
            raise ConfigurationError(f"model {model!r} runs on another server: name a model that runs on this computer")

    def close(self) -> None:
        if self._owns_client:
            self._client.close()


READY_PATHS: dict[str, tuple[str, ...]] = {"ollama": ("/api/version", "/api/ps"), "openai": ("/v1/models",)}


class ModelServerCheck:
    """``ReadinessCheck``: the local model server answers its version and loaded-model endpoints within a short
    timeout (no retries). Uses the service's hardened, loopback-only client; its owner closes it."""

    name = "model_server"

    def __init__(self, client: httpx.Client, provider: str, *, timeout_s: float = 2.0) -> None:
        self._client, self.provider = client, provider
        self._timeout = httpx.Timeout(timeout_s)

    def _get(self, path: str) -> dict[str, Any]:
        try:
            response = self._client.get(path, timeout=self._timeout)
        except httpx.HTTPError as exc:
            raise ProviderError(f"{self.provider} {path} unreachable: {type(exc).__name__}") from exc
        if response.status_code >= 400:
            raise ProviderError(f"{self.provider} {path} returned {response.status_code}")
        try:
            return response.json()
        except ValueError as exc:
            raise ProviderError(f"{self.provider} {path} returned non-JSON response") from exc

    def check(self) -> str:
        data = {path: self._get(path) for path in READY_PATHS[self.provider]}
        if self.provider == "ollama":
            loaded = [
                f"{m.get('name')} ({int(m.get('size_vram') or 0) / 1e9:.1f} GB VRAM)"
                for m in data["/api/ps"].get("models", [])
            ]
            return f"ollama {data['/api/version'].get('version')}; loaded: {', '.join(loaded) or 'none'}"
        return "models: " + ", ".join(str(m.get("id")) for m in data["/v1/models"].get("data", []))
