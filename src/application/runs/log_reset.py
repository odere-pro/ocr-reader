from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Literal, Protocol, runtime_checkable

from application.ports import EventSink
from domain.kernel.errors import InvalidRequest, StorageFailed

Scope = Literal["events", "all"]
SCOPES: dict[str, Scope] = {"events": "events", "all": "all"}


@dataclass(frozen=True)
class LogReset:
    scope: Scope
    events: int
    runs: int = 0
    pages: int = 0
    wiped: bool = True


@runtime_checkable
class ResetLogs(Protocol):
    def reset_logs(self, scope: str) -> LogReset: ...


class LogResetter(Protocol):
    def reset(self, scope: Scope) -> LogReset: ...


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
