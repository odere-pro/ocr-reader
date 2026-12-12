"""One bounded poll for tests that wait on real OS state: a child process, a port, a socket file or a database row.

A fake clock cannot drive these, so this is the one place a test sleeps. Use an event when the code under test
can set one.
"""

from __future__ import annotations

import time
from collections.abc import Callable

POLL_S = 0.02


def wait_until(check: Callable[[], object], timeout_s: float, poll_s: float = POLL_S) -> bool:
    """True once ``check()`` is true; False when ``timeout_s`` runs out first."""
    end = time.monotonic() + timeout_s
    while not check():
        if time.monotonic() >= end:
            return False
        time.sleep(poll_s)  # lint-tests: ok polls real OS state that no fake clock drives; bounded by timeout_s
    return True
