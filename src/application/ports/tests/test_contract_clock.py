from __future__ import annotations

import pytest

from application.ports import Clock
from application.ports.fakes import FixedClock
from wiring import SystemClock

pytestmark = pytest.mark.req("REQ-28")

CONTRACTS = ("Clock",)


@pytest.fixture(params=["fake", "real"])
def clock(request: pytest.FixtureRequest) -> Clock:
    return FixedClock(step=0.5) if request.param == "fake" else SystemClock()


def test_now_is_aware_utc_and_monotonic_does_not_go_back(clock: Clock) -> None:
    assert clock.now().utcoffset() is not None
    first = clock.monotonic()
    assert clock.monotonic() >= first
