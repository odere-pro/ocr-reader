"""``CheckReadiness`` for the service: run each wired ``ReadinessCheck`` and collect pass/fail per check."""

from __future__ import annotations

import time
from collections.abc import Sequence

from application.ports import CheckResult, Readiness, ReadinessCheck

MAX_DETAIL = 300


def run_check(check: ReadinessCheck) -> CheckResult:
    start = time.monotonic()
    try:
        detail, ok = check.check(), True
    except Exception as exc:  # a failing dependency is a result, never an error of the probe
        detail, ok = f"{type(exc).__name__}: {exc}", False
    return CheckResult(name=check.name, ok=ok, detail=str(detail)[:MAX_DETAIL], seconds=time.monotonic() - start)


class ServiceReadiness:
    """Mixin for ``ParseStatementService``: ``checks`` are set by its constructor."""

    checks: Sequence[ReadinessCheck]
    _closed: bool

    def ready(self) -> Readiness:
        """Run every readiness check in order; a closed service is never ready."""
        if self._closed:
            results = [CheckResult(name="service", ok=False, detail="service is closed")]
        else:
            results = [run_check(c) for c in self.checks]
        return Readiness(ready=all(r.ok for r in results), checks=results)
