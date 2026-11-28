"""``ParseOptions`` from an interface's arguments: None keeps the default, a bad value is an ``InvalidRequest``."""

from __future__ import annotations

import math
import re
from typing import Any

from pydantic import ValidationError

from application.ports import ParseOptions
from domain.errors import InvalidRequest

_CURRENCY = re.compile(r"[A-Z]{3}")


def checked_currency(currency: str | None) -> str | None:
    if currency is not None and not _CURRENCY.fullmatch(currency):
        raise InvalidRequest("default_currency must be a three-letter upper-case code, e.g. SEK")
    return currency


def checked_options(**given: Any) -> ParseOptions:
    values = {k: v for k, v in given.items() if v is not None}
    checked_currency(values.get("default_currency"))
    timeout_s = values.get("timeout_s")
    if timeout_s is not None and not (math.isfinite(timeout_s) and timeout_s > 0):  # 0 would mean no limit
        raise InvalidRequest("timeout_s must be a number of seconds over 0")
    try:
        return ParseOptions(**values)
    except ValidationError as exc:
        first = exc.errors()[0]
        raise InvalidRequest(f"{'.'.join(str(p) for p in first['loc'])}: {first['msg']}") from exc
