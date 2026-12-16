from __future__ import annotations

import math
import re
from collections.abc import Mapping
from dataclasses import dataclass, field, fields
from types import MappingProxyType
from typing import Any
from urllib.parse import urlparse

from ops.gateway.codes import BAD_CONFIG
from ops.gateway.errors import GatewayError
from ops.gateway.hosts import is_loopback_host

APP = "app"
EVAL = "eval"
USES = frozenset({APP, EVAL})
DEFAULT_HOSTS = frozenset({"127.0.0.1", "::1", "localhost"})
DEFAULT_TIME_LIMIT_S = 120.0
SHA256 = re.compile(r"[0-9a-f]{64}")
URL_SCHEMES = frozenset({"http", "https"})
_SETS = ("allowed_hosts", "eval_hosts", "eval_digests")


def _check(ok: bool) -> None:
    if not ok:
        raise GatewayError(BAD_CONFIG)


def _known(cls: type, mapping: Mapping[str, object]) -> dict[str, Any]:
    _check(isinstance(mapping, Mapping))
    names = {f.name for f in fields(cls)}
    _check(not set(mapping) - names)
    return {name: mapping[name] for name in names if name in mapping}


def _is_price(value: object) -> bool:
    return type(value) in (int, float) and math.isfinite(value) and value >= 0  # type: ignore[arg-type]


def _names(value: object) -> frozenset[str]:
    _check(not isinstance(value, str) and isinstance(value, list | tuple | set | frozenset))
    items = list(value)  # type: ignore[arg-type]
    _check(all(isinstance(item, str) and item.strip() for item in items))
    return frozenset(item.strip().strip("[]").lower() for item in items)


@dataclass(frozen=True)
class RouteConfig:
    base_url: str
    use: str = APP
    key_env: str = ""
    price_in: float = 0.0
    price_out: float = 0.0

    def __post_init__(self) -> None:
        _check(isinstance(self.base_url, str) and isinstance(self.key_env, str))
        parsed = urlparse(self.base_url)
        _check(parsed.scheme in URL_SCHEMES and bool(parsed.hostname))
        _check(self.use in USES and _is_price(self.price_in) and _is_price(self.price_out))

    @property
    def host(self) -> str:
        return (urlparse(self.base_url).hostname or "").lower()

    @property
    def scheme(self) -> str:
        return urlparse(self.base_url).scheme

    @classmethod
    def from_mapping(cls, mapping: Mapping[str, object]) -> RouteConfig:
        given = _known(cls, mapping)
        _check("base_url" in given)
        return cls(**given)


@dataclass(frozen=True)
class GatewayConfig:
    routes: Mapping[str, RouteConfig] = field(default_factory=lambda: MappingProxyType({}))
    profile: str = APP
    allowed_hosts: frozenset[str] = DEFAULT_HOSTS
    eval_hosts: frozenset[str] = frozenset()
    eval_digests: frozenset[str] = frozenset()
    max_concurrent_calls: int = 1
    time_limit_s: float = DEFAULT_TIME_LIMIT_S

    def __post_init__(self) -> None:
        _check(self.profile in USES)
        _check(all(isinstance(route, RouteConfig) for route in self.routes.values()))
        _check(all(is_loopback_host(host) for host in self.allowed_hosts))
        _check(all(SHA256.fullmatch(digest) for digest in self.eval_digests))
        _check(type(self.max_concurrent_calls) is int and self.max_concurrent_calls >= 1)
        limit = self.time_limit_s
        _check(type(limit) in (int, float) and math.isfinite(limit) and limit > 0)
        object.__setattr__(self, "routes", MappingProxyType(dict(self.routes)))
        object.__setattr__(self, "time_limit_s", float(limit))

    @classmethod
    def from_mapping(cls, mapping: Mapping[str, object]) -> GatewayConfig:
        given = _known(cls, mapping)
        routes = given.get("routes", {})
        _check(isinstance(routes, Mapping))
        _check(all(isinstance(route, Mapping) for route in routes.values()))
        given["routes"] = {name: RouteConfig.from_mapping(route) for name, route in routes.items()}
        for name in _SETS:
            if name in given:
                given[name] = _names(given[name])
        return cls(**given)
