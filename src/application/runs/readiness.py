from __future__ import annotations

from collections.abc import Sequence

from application.ports import CheckResult, Clock, Readiness, ReadinessCheck

MAX_DETAIL = 300


def run_check(check: ReadinessCheck, clock: Clock) -> CheckResult:
    start = clock.monotonic()
    try:
        detail, ok = check.check(), True
    except Exception as exc:
        detail, ok = f"{type(exc).__name__}: {exc}", False
    return CheckResult(name=check.name, ok=ok, detail=str(detail)[:MAX_DETAIL], seconds=clock.monotonic() - start)


class ServiceReadiness:
    checks: Sequence[ReadinessCheck]
    clock: Clock
    _closed: bool

    def ready(self) -> Readiness:
        if self._closed:
            results = [CheckResult(name="service", ok=False, detail="service is closed")]
        else:
            results = [run_check(c, self.clock) for c in self.checks]
        return Readiness(ready=all(r.ok for r in results), checks=results)
