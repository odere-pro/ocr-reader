from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from types import MappingProxyType

from ops.observe.ports import Event

CODE_FIELDS = ("code", "error_code")
TIME_FIELD = "ms"
COUNT_FIELDS = ("rows", "pages", "bytes", "calls", "count", "in_tokens", "out_tokens")


@dataclass(frozen=True)
class Metrics:
    counts: Mapping[str, int]
    codes: Mapping[str, int]
    ms_total: Mapping[str, float]
    ms_max: Mapping[str, float]
    totals: Mapping[str, int]


def _number(value: object) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def _add(event: Event, codes: Counter[str], totals: Counter[str]) -> None:
    for key in CODE_FIELDS:
        value = event.fields.get(key)
        if isinstance(value, str):
            codes[value] += 1
    for key in COUNT_FIELDS:
        value = event.fields.get(key)
        if isinstance(value, int) and not isinstance(value, bool):
            totals[key] += value


def metrics(events: Iterable[Event]) -> Metrics:
    counts: Counter[str] = Counter()
    codes: Counter[str] = Counter()
    totals: Counter[str] = Counter()
    ms_total: dict[str, float] = {}
    ms_max: dict[str, float] = {}
    for event in events:
        counts[event.name] += 1
        _add(event, codes, totals)
        ms = event.fields.get(TIME_FIELD)
        if _number(ms):
            ms_total[event.name] = ms_total.get(event.name, 0.0) + float(ms)  # type: ignore[arg-type]
            ms_max[event.name] = max(ms_max.get(event.name, 0.0), float(ms))  # type: ignore[arg-type]
    return Metrics(
        MappingProxyType(dict(counts)),
        MappingProxyType(dict(codes)),
        MappingProxyType(ms_total),
        MappingProxyType(ms_max),
        MappingProxyType(dict(totals)),
    )
