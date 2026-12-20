from __future__ import annotations

from typing import Any

from application.ports import RunCancelStore
from domain.kernel.errors import StorageFailed


class ServiceCancel:
    cancels: RunCancelStore | None

    def _open(self) -> None:
        raise NotImplementedError

    def active_runs(self) -> list[dict[str, Any]]:
        return self._wired().active()

    def cancel_run(self, run_id: str) -> bool:
        return self._wired().request(run_id)

    def _wired(self) -> RunCancelStore:
        self._open()
        if self.cancels is None:
            raise StorageFailed("no run database is wired")
        return self.cancels

    def _cancel_requested(self, run_id: str) -> bool:
        return self.cancels is not None and self.cancels.requested(run_id)
