from __future__ import annotations

from datetime import UTC, datetime, timedelta

START = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)


class FixedClock:
    def __init__(self, start: datetime = START, *, step: float = 0.0) -> None:
        if start.utcoffset() is None:
            raise ValueError("naive_start")
        if step < 0:
            raise ValueError("negative_step")
        self._start, self._step, self._elapsed_s = start.astimezone(UTC), step, 0.0

    def now(self) -> datetime:
        return self._start + timedelta(seconds=self._elapsed_s)

    def monotonic(self) -> float:
        self.advance(self._step)
        return self._elapsed_s

    def advance(self, seconds: float) -> None:
        if seconds < 0:
            raise ValueError("negative_step")
        self._elapsed_s += seconds
