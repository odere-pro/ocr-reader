"""Dates the balance chain cannot verify, and the period a statement prints. Pure."""

from __future__ import annotations

import re
from datetime import date, timedelta
from typing import TYPE_CHECKING

from domain.values import infer_date_format, normalize_text, parse_date, parse_date_with

if TYPE_CHECKING:
    from domain.normalise import Normalised, _Row

MAX_LISTED = 10
PERIOD_SLACK_DAYS = 3
VALUE_DATE_MAX_GAP_DAYS = 14
_PERIOD_RE = re.compile(
    r"(?i)(?:period|periode|statement period|kontoperiod|zeitraum)\s*:?\s*"
    r"(\d{1,4}[-./]\d{1,2}[-./]\d{1,4})\s*(?:–|—|-|till|to|bis)\s*(\d{1,4}[-./]\d{1,2}[-./]\d{1,4})"  # noqa: RUF001  intentional: Unicode minus/dash/space variants are parsed on purpose
)


def statement_period(text: str) -> tuple[date, date] | None:
    """The period printed in the statement header ("Period: 2026-09-28 – 2026-11-27"), if there is one."""  # noqa: RUF002  intentional: Unicode minus/dash/space variants are parsed on purpose
    m = _PERIOD_RE.search(text or "")
    if not m:
        return None
    fmt = infer_date_format([m.group(1), m.group(2)])
    start = parse_date_with(m.group(1), fmt) if fmt else parse_date(m.group(1))
    end = parse_date_with(m.group(2), fmt) if fmt else parse_date(m.group(2))
    if start is None or end is None or end < start:
        return None
    return start, end


def check_dates(rows: list[_Row], out: Normalised, period: tuple[date, date] | None) -> None:
    """Flag dates the balance chain can't verify (rows are oldest first here). Flagged pages get re-read."""
    check = out.date_check
    check.checked = len(rows)
    if period:
        check.period_start, check.period_end = period
    slack = timedelta(days=PERIOD_SLACK_DAYS)
    flagged: dict[int, str] = {}
    for i, r in enumerate(rows):
        prev_d = rows[i - 1].booking if i > 0 else None
        next_d = rows[i + 1].booking if i + 1 < len(rows) else None
        # Out of order: a row later than the next one AND later than the previous one is the odd one out;
        # a row earlier than the previous one is out of order otherwise.
        if prev_d and next_d and r.booking > next_d and r.booking > prev_d:
            flagged[i] = "later than its neighbours"
        elif prev_d and r.booking < prev_d and (i - 1) not in flagged:
            flagged[i] = "earlier than the row before"
        if r.value and abs((r.booking - r.value).days) > VALUE_DATE_MAX_GAP_DAYS:
            flagged.setdefault(i, f"value date {r.value} is {abs((r.booking - r.value).days)} days from booking")
        if period and not (period[0] - slack <= r.booking <= period[1] + slack):
            flagged.setdefault(i, f"outside the statement period {period[0]} – {period[1]}")  # noqa: RUF001  intentional: Unicode minus/dash/space variants are parsed on purpose
    check.flagged = len(flagged)
    check.details = [
        f"{rows[i].booking} {normalize_text(rows[i].raw.values.get('description'))} "
        f"(page {rows[i].raw.page} row {rows[i].raw.row}): {why}"
        for i, why in list(flagged.items())[:MAX_LISTED]
    ]
    out.break_pages |= {rows[i].raw.page for i in flagged}
