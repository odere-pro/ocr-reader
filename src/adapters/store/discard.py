"""``ArtifactStore`` that keeps nothing: the caller gets the result in memory, and no job can read another one's."""

from __future__ import annotations

from collections.abc import Collection, Sequence
from typing import Any


class DiscardArtifactStore:
    def find_job(self, idempotency_key: str) -> str | None:
        return None

    def save_bytes(self, job_id: str, name: str, data: bytes) -> str:
        return ""

    def save_text(self, job_id: str, name: str, text: str) -> str:
        return ""

    def load_text(self, job_id: str, name: str) -> tuple[str, str] | None:
        return None

    def discard(self, job_id: str, folders: Sequence[str], *, keep: Collection[str]) -> None:
        pass

    def append_run(self, record: dict[str, Any]) -> None:
        pass
