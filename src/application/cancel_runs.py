"""``CancelRuns`` for the service: list the jobs in progress, of every process on this run database, and stop one."""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

from domain.errors import StorageFailed


@runtime_checkable
class CancelRuns(Protocol):
    def active_runs(self) -> list[dict[str, Any]]:
        """The jobs in progress, newest first. Raises ``StorageFailed``."""
        ...

    def cancel_run(self, run_id: str) -> bool:
        """Ask a job to stop at its next checkpoint. False when it is not in progress. Raises ``StorageFailed``."""
        ...


class RunCancels(Protocol):
    """Outbound: the store where one process asks and another one looks."""

    def active(self) -> list[dict[str, Any]]: ...

    def request(self, run_id: str) -> bool: ...

    def requested(self, run_id: str) -> bool:
        """Asked at every checkpoint of a job: cheap, and never raises."""
        ...


class ServiceCancel:
    """Mixin for ``ParseStatementService``: ``cancels`` is set by its constructor."""

    cancels: RunCancels | None

    def _open(self) -> None:
        raise NotImplementedError

    def active_runs(self) -> list[dict[str, Any]]:
        return self._wired().active()

    def cancel_run(self, run_id: str) -> bool:
        return self._wired().request(run_id)

    def _wired(self) -> RunCancels:
        self._open()
        if self.cancels is None:
            raise StorageFailed("no run database is wired")
        return self.cancels

    def _cancel_requested(self, run_id: str) -> bool:
        return self.cancels is not None and self.cancels.requested(run_id)
