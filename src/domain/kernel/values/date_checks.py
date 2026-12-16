from __future__ import annotations

import re
from datetime import date

from domain.kernel.values.values import infer_date_format, parse_date, parse_date_with

MAX_LISTED = 10
_PERIOD_RE = re.compile(
    r"(?i)(?:period|periode|statement period|kontoperiod|zeitraum)\s*:?\s*"
    r"(\d{1,4}[-./]\d{1,2}[-./]\d{1,4})\s*(?:–|—|-|till|to|bis)\s*(\d{1,4}[-./]\d{1,2}[-./]\d{1,4})"  # noqa: RUF001
)


def statement_period(text: str) -> tuple[date, date] | None:
    m = _PERIOD_RE.search(text or "")
    if not m:
        return None
    fmt = infer_date_format([m.group(1), m.group(2)])
    start = parse_date_with(m.group(1), fmt) if fmt else parse_date(m.group(1))
    end = parse_date_with(m.group(2), fmt) if fmt else parse_date(m.group(2))
    if start is None or end is None or end < start:
        return None
    return start, end
