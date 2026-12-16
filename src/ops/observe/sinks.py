from __future__ import annotations

import json
from typing import Any, TextIO

from ops.observe.codes import BAD_FIELD
from ops.observe.config import ObserveConfig
from ops.observe.errors import ObserveError
from ops.observe.events import make_event
from ops.observe.ports import Event

NAME_KEY = "event"
AT_KEY = "at"


class JsonlSink:
    def __init__(self, stream: TextIO) -> None:
        self._stream = stream

    def emit(self, event: Event) -> None:
        line = {NAME_KEY: event.name, AT_KEY: event.at, **event.fields}
        self._stream.write(json.dumps(line, separators=(",", ":"), allow_nan=False) + "\n")
        self._stream.flush()


def parse_line(line: str, config: ObserveConfig) -> Event:
    try:
        found: Any = json.loads(line)
    except ValueError as exc:
        raise ObserveError(BAD_FIELD) from exc
    if not isinstance(found, dict):
        raise ObserveError(BAD_FIELD)
    name, at = found.pop(NAME_KEY, None), found.pop(AT_KEY, None)
    if not isinstance(name, str) or type(at) not in (int, float):
        raise ObserveError(BAD_FIELD)
    return make_event(name, found, config, at=float(at))
