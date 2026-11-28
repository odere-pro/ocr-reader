"""``ResetLogs`` for the service: delete the log, and with scope ``all`` the run history too. Never a job's files."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Literal, Protocol, runtime_checkable

from application.ports import EventSink
from domain.errors import InvalidRequest, StorageFailed

Scope = Literal["events", "all"]
SCOPES: dict[str, Scope] = {"events": "events", "all": "all"}


@dataclass(frozen=True)
class LogReset:
    """How many rows were deleted. ``wiped``: no old text is left in the free space of the database file."""

    scope: Scope
    events: int
    runs: int = 0
    pages: int = 0
    wiped: bool = True


@runtime_checkable
class ResetLogs(Protocol):
    def reset_logs(self, scope: str) -> LogReset:
        """Delete the log of jobs that are not running. Raises ``InvalidRequest`` or ``StorageFailed``."""
        ...


class LogResetter(Protocol):
    """Outbound: the store that holds the log."""

    def reset(self, scope: Scope) -> LogReset: ...


class ServiceLogReset:
    """Mixin for ``ParseStatementService``: ``log_reset`` and ``events`` are set by its constructor."""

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
