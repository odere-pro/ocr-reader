from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Protocol

Value = str | int | float | bool | None


@dataclass(frozen=True)
class Event:
    name: str
    at: float
    fields: Mapping[str, Value]


class EventSink(Protocol):
    def emit(self, event: Event) -> None: ...


class Clock(Protocol):
    def now(self) -> float: ...
