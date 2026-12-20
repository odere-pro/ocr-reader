from __future__ import annotations

from dataclasses import asdict

from application.ports import EventSink, LogReset, LogResetter, Scope
from domain.kernel.errors import InvalidRequest, StorageFailed

SCOPES: dict[str, Scope] = {"events": "events", "all": "all"}


class ServiceLogReset:
    log_reset: LogResetter | None
    events: EventSink

    def _open(self) -> None:
        raise NotImplementedError

    def reset_logs(self, scope: str) -> LogReset:
        self._open()
        checked = SCOPES.get(scope)
        if checked is None:
            raise InvalidRequest(f"scope must be one of {', '.join(SCOPES)}")
        if self.log_reset is None:
            raise StorageFailed("no run database is wired")
        done = self.log_reset.reset(checked)
        self.events.emit("logs.reset", **asdict(done))
        return done
