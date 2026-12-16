from __future__ import annotations

from datetime import date, timedelta
from typing import TYPE_CHECKING

from domain.kernel.values import MAX_LISTED, normalize_text

if TYPE_CHECKING:
    from domain.statement.normalise.normalise import Normalised, _Row

PERIOD_SLACK_DAYS = 3
VALUE_DATE_MAX_GAP_DAYS = 14


def check_dates(rows: list[_Row], out: Normalised, period: tuple[date, date] | None) -> None:
    check = out.date_check
    check.checked = len(rows)
    if period:
        check.period_start, check.period_end = period
    slack = timedelta(days=PERIOD_SLACK_DAYS)
    flagged: dict[int, str] = {}
    for i, r in enumerate(rows):
        prev_d = rows[i - 1].booking if i > 0 else None
        next_d = rows[i + 1].booking if i + 1 < len(rows) else None
        if prev_d and next_d and r.booking > next_d and r.booking > prev_d:
            flagged[i] = "later than its neighbours"
        elif prev_d and r.booking < prev_d and (i - 1) not in flagged:
            flagged[i] = "earlier than the row before"
        if r.value and abs((r.booking - r.value).days) > VALUE_DATE_MAX_GAP_DAYS:
            flagged.setdefault(i, f"value date {r.value} is {abs((r.booking - r.value).days)} days from booking")
        if period and not (period[0] - slack <= r.booking <= period[1] + slack):
            flagged.setdefault(i, f"outside the statement period {period[0]} – {period[1]}")  # noqa: RUF001
    check.flagged = len(flagged)
    check.details = [
        f"{rows[i].booking} {normalize_text(rows[i].raw.values.get('description'))} "
        f"(page {rows[i].raw.page} row {rows[i].raw.row}): {why}"
        for i, why in list(flagged.items())[:MAX_LISTED]
    ]
    out.break_pages |= {rows[i].raw.page for i in flagged}
