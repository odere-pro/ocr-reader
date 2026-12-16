from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

from domain.kernel.errors import StorageFailed


@runtime_checkable
class CancelRuns(Protocol):
    def active_runs(self) -> list[dict[str, Any]]: ...

    def cancel_run(self, run_id: str) -> bool: ...


class RunCancels(Protocol):
    def active(self) -> list[dict[str, Any]]: ...

    def request(self, run_id: str) -> bool: ...

    def requested(self, run_id: str) -> bool: ...


class ServiceCancel:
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
