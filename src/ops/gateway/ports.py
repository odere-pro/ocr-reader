from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol


@dataclass(frozen=True)
class ModelCall:
    base_url: str
    model: str
    prompt: str
    key: str = field(default="", repr=False)


@dataclass(frozen=True)
class Completion:
    text: str
    in_tokens: int = 0
    out_tokens: int = 0


class ModelClient(Protocol):
    def complete(self, call: ModelCall, timeout_s: float) -> Completion: ...


class Clock(Protocol):
    def monotonic(self) -> float: ...
