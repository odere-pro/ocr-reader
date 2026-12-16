from __future__ import annotations

import math
import re
import time
from collections.abc import Mapping

from ops.observe.codes import BAD_FIELD
from ops.observe.config import ObserveConfig
from ops.observe.errors import ObserveError
from ops.observe.ports import Clock, Event, EventSink, Value

EVENT_NAME = re.compile(r"[a-z][a-z0-9_.]{0,63}")
TOKEN = re.compile(r"[A-Za-z0-9_.:@/+-]{1,128}")


def _allowed(value: object) -> bool:
    if value is None or isinstance(value, bool | int):
        return True
    if isinstance(value, float):
        return math.isfinite(value)
    return isinstance(value, str) and TOKEN.fullmatch(value) is not None


def make_event(name: str, fields: Mapping[str, Value], config: ObserveConfig, *, at: float) -> Event:
    if not EVENT_NAME.fullmatch(name):
        raise ObserveError(BAD_FIELD)
    for key, value in fields.items():
        if key not in config.fields or not _allowed(value):
            raise ObserveError(BAD_FIELD)
    return Event(name, at, dict(fields))


class SystemClock:
    def now(self) -> float:
        return time.time()


class Recorder:
    def __init__(self, config: ObserveConfig, sink: EventSink, clock: Clock | None = None) -> None:
        self._config, self._sink = config, sink
        self._clock = clock or SystemClock()

    def emit(self, name: str, **fields: Value) -> None:
        self._sink.emit(make_event(name, fields, self._config, at=self._clock.now()))
