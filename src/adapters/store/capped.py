"""``FsArtifactStore`` for a small tmpfs: only the newest jobs stay, and no run log is kept beside the database.

The delete ignores a missing file: it is the first job, or another thread removed it.
"""

from __future__ import annotations

import contextlib
import shutil
from pathlib import Path
from typing import Any

from adapters.store.fs import FsArtifactStore

MAX_JOBS = 20


class CappedArtifactStore(FsArtifactStore):
    def __init__(self, root: Path | str, *, max_jobs: int = MAX_JOBS) -> None:
        super().__init__(root)
        self.max_jobs = max_jobs

    def save_bytes(self, job_id: str, name: str, data: bytes) -> str:
        if not (self.root / job_id).exists():
            self._make_room()
        return super().save_bytes(job_id, name, data)

    def append_run(self, record: dict[str, Any]) -> None:
        pass

    def _make_room(self) -> None:
        with contextlib.suppress(FileNotFoundError):
            jobs = sorted((p for p in self.root.iterdir() if p.is_dir()), key=lambda p: p.stat().st_mtime)
            for old in jobs[: max(0, len(jobs) - self.max_jobs + 1)]:
                shutil.rmtree(old, ignore_errors=True)
