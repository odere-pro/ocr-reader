from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone

import pytest

from application.ports import Clock
from application.ports.fakes import START, FixedClock
from wiring import SystemClock

STOCKHOLM = timezone(timedelta(hours=1))


@pytest.mark.req("REQ-28")
@pytest.mark.parametrize("clock", [FixedClock(), SystemClock()], ids=["fixed", "system"])
def test_each_clock_gives_utc_time_with_its_offset_and_a_time_that_never_goes_back(clock: Clock):
    first, now = clock.monotonic(), clock.now()
    assert now.tzinfo is UTC
    assert now.utcoffset() == timedelta(0)
    assert clock.monotonic() >= first


@pytest.mark.req("REQ-28")
def test_the_fixed_clock_moves_only_when_told():
    clock = FixedClock(step=2.5)
    assert (clock.monotonic(), clock.monotonic()) == (2.5, 5.0)
    clock.advance(10)
    assert clock.monotonic() == 17.5
    assert clock.now() == START + timedelta(seconds=17.5)


@pytest.mark.req("REQ-28")
def test_the_fixed_clock_turns_a_local_start_into_utc():
    clock = FixedClock(datetime(2026, 12, 1, 10, 0, tzinfo=STOCKHOLM))
    assert clock.now() == START
    assert clock.now().tzinfo is UTC


@pytest.mark.req("REQ-28")
@pytest.mark.parametrize(
    ("make", "code"),
    [
        (lambda: FixedClock(datetime(2026, 12, 1, 9, 0)), "naive_start"),
        (lambda: FixedClock(step=-1), "negative_step"),
        (lambda: FixedClock().advance(-1), "negative_step"),
    ],
)
def test_the_fixed_clock_refuses_a_naive_start_and_a_step_back(make, code: str):
    with pytest.raises(ValueError, match=code):
        make()
