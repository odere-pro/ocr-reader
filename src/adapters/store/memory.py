"""In-memory adapters for tests and for host apps that store results themselves."""

from __future__ import annotations

from collections.abc import Collection, Sequence
from typing import Any


class MemoryArtifactStore:
    def __init__(self) -> None:
        self.files: dict[str, bytes] = {}
        self.runs: list[dict[str, Any]] = []

    def find_job(self, idempotency_key: str) -> str | None:
        job_id = idempotency_key[:16]
        return job_id if f"{job_id}/metadata.json" in self.files else None

    def save_bytes(self, job_id: str, name: str, data: bytes) -> str:
        key = f"{job_id}/{name}"
        self.files[key] = data
        return f"memory://{key}"

    def save_text(self, job_id: str, name: str, text: str) -> str:
        return self.save_bytes(job_id, name, text.encode("utf-8"))

    def load_text(self, job_id: str, name: str) -> tuple[str, str] | None:
        key = f"{job_id}/{name}"
        return (self.files[key].decode("utf-8"), f"memory://{key}") if key in self.files else None

    def discard(self, job_id: str, folders: Sequence[str], *, keep: Collection[str]) -> None:
        prefixes = tuple(f"{job_id}/{folder}/" for folder in folders)
        wanted = {f"{job_id}/{name}" for name in keep}
        self.files = {k: v for k, v in self.files.items() if k in wanted or not k.startswith(prefixes)}

    def append_run(self, record: dict[str, Any]) -> None:
        self.runs.append(record)
