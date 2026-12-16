from __future__ import annotations

import threading
from dataclasses import dataclass, replace

from ops.gateway.config import RouteConfig
from ops.gateway.ports import Completion

TOKENS_PER_PRICE = 1_000_000


@dataclass(frozen=True)
class Usage:
    calls: int = 0
    in_tokens: int = 0
    out_tokens: int = 0
    cost: float = 0.0


class UsageCounter:
    def __init__(self) -> None:
        self._usage = Usage()
        self._lock = threading.Lock()

    def add(self, route: RouteConfig, completion: Completion) -> None:
        cost = (completion.in_tokens * route.price_in + completion.out_tokens * route.price_out) / TOKENS_PER_PRICE
        with self._lock:
            now = self._usage
            self._usage = replace(
                now,
                calls=now.calls + 1,
                in_tokens=now.in_tokens + completion.in_tokens,
                out_tokens=now.out_tokens + completion.out_tokens,
                cost=now.cost + cost,
            )

    def snapshot(self) -> Usage:
        with self._lock:
            return self._usage
