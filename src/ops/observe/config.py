from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass

from ops.observe.codes import BAD_CONFIG
from ops.observe.errors import ObserveError

FIELD_NAME = re.compile(r"[a-z][a-z0-9_]{0,63}")
TEXT_NAMES = frozenset({"payee", "counterparty", "merchant", "description", "text", "memo", "prompt", "answer"})
DEFAULT_FIELDS = frozenset(
    {
        "run_id",
        "job_id",
        "trace_id",
        "code",
        "error_code",
        "status",
        "ok",
        "route",
        "model",
        "ms",
        "count",
        "rows",
        "pages",
        "bytes",
        "calls",
        "in_tokens",
        "out_tokens",
    }
)


def _fields(value: object) -> frozenset[str]:
    if isinstance(value, str) or not isinstance(value, list | tuple | set | frozenset):
        raise ObserveError(BAD_CONFIG)
    return frozenset(value)  # type: ignore[arg-type]


@dataclass(frozen=True)
class ObserveConfig:
    fields: frozenset[str] = DEFAULT_FIELDS

    def __post_init__(self) -> None:
        names = self.fields
        if not names or not all(isinstance(n, str) and FIELD_NAME.fullmatch(n) for n in names):
            raise ObserveError(BAD_CONFIG)
        if names & TEXT_NAMES:
            raise ObserveError(BAD_CONFIG)

    @classmethod
    def from_mapping(cls, mapping: Mapping[str, object]) -> ObserveConfig:
        if set(mapping) - {"fields"}:
            raise ObserveError(BAD_CONFIG)
        if "fields" not in mapping:
            return cls()
        return cls(fields=_fields(mapping["fields"]))
