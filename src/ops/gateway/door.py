from __future__ import annotations

import threading
import time
from collections.abc import Mapping

from ops.gateway.codes import KEY_MISSING, MODEL_ERROR, ROUTE_REFUSED, TIMEOUT
from ops.gateway.config import EVAL, GatewayConfig, RouteConfig
from ops.gateway.errors import GatewayError
from ops.gateway.hosts import is_loopback_host
from ops.gateway.ports import Clock, Completion, ModelCall, ModelClient
from ops.gateway.usage import Usage, UsageCounter

EVAL_SCHEME = "https"


class SystemClock:
    def monotonic(self) -> float:
        return time.monotonic()


class _Outcome:
    def __init__(self) -> None:
        self.done = threading.Event()
        self.value: Completion | None = None
        self.error: GatewayError | None = None

    def result(self) -> Completion:
        if self.error is not None:
            raise self.error
        if self.value is None:
            raise GatewayError(MODEL_ERROR)
        return self.value


class Gateway:
    def __init__(
        self,
        config: GatewayConfig,
        client: ModelClient,
        *,
        keys: Mapping[str, str] | None = None,
        clock: Clock | None = None,
    ) -> None:
        self._config, self._client = config, client
        self._keys = dict(keys or {})
        self._clock = clock or SystemClock()
        self._slots = threading.BoundedSemaphore(config.max_concurrent_calls)
        self._usage = UsageCounter()

    def usage(self) -> Usage:
        return self._usage.snapshot()

    def missing_keys(self) -> tuple[str, ...]:
        routes = self._config.routes.items()
        return tuple(sorted(name for name, route in routes if route.key_env and not self._key_of(route)))

    def call(
        self, route: str, *, model: str, prompt: str, input_sha256: str, time_limit_s: float | None = None
    ) -> Completion:
        chosen = self._open(route, input_sha256)
        key = self._key_of(chosen)
        if chosen.key_env and not key:
            raise GatewayError(KEY_MISSING)
        limit = self._config.time_limit_s if time_limit_s is None else min(self._config.time_limit_s, time_limit_s)
        completion = self._run(ModelCall(base_url=chosen.base_url, model=model, prompt=prompt, key=key), limit)
        self._usage.add(chosen, completion)
        return completion

    def _key_of(self, route: RouteConfig) -> str:
        return self._keys.get(route.key_env, "").strip() if route.key_env else ""

    def _open(self, name: str, input_sha256: str) -> RouteConfig:
        route = self._config.routes.get(name)
        if route is None or not self._opens(route, input_sha256):
            raise GatewayError(ROUTE_REFUSED)
        return route

    def _opens(self, route: RouteConfig, input_sha256: str) -> bool:
        config = self._config
        if route.use == EVAL:
            listed = input_sha256.lower() in config.eval_digests
            return config.profile == EVAL and listed and route.scheme == EVAL_SCHEME and route.host in config.eval_hosts
        return route.host in config.allowed_hosts and is_loopback_host(route.host)

    def _run(self, call: ModelCall, limit: float) -> Completion:
        if not limit > 0:
            raise GatewayError(TIMEOUT)
        deadline = self._clock.monotonic() + limit
        if not self._slots.acquire(timeout=limit):
            raise GatewayError(TIMEOUT)
        left = max(0.0, deadline - self._clock.monotonic())
        outcome = _Outcome()
        worker = threading.Thread(target=self._work, args=(call, left, outcome), daemon=True)
        worker.start()
        if not outcome.done.wait(left):
            raise GatewayError(TIMEOUT)
        return outcome.result()

    def _work(self, call: ModelCall, timeout_s: float, outcome: _Outcome) -> None:
        try:
            outcome.value = self._client.complete(call, timeout_s)
        except GatewayError as exc:
            outcome.error = exc
        except Exception:
            outcome.error = GatewayError(MODEL_ERROR)
        finally:
            self._slots.release()
            outcome.done.set()
