"""Filesystem adapters: job folders + runs.jsonl (``ArtifactStore``).

``_TEMP`` matches the names that ``_write`` gives its temp files. ``RUNS_FILE`` holds one line per run. A link
that leads out of the root is refused. A link, or a file where the folder goes, blocks every later save. The
walks do not enter linked folders. Dotfiles are a concurrent writer's temp files, because ``safe_name`` strips
leading dots from artifacts. When no live run of the job can own a temp file, the cleanup runs against
processes. A leftover that cannot go must not fail the new run.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import tempfile
from collections.abc import Collection, Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from adapters.store.job_lock import job_lock

_TEMP = re.compile(r"\..+\.[a-z0-9_]{8}\.tmp")
_SAFE = re.compile(r"[^A-Za-z0-9._ ()\-åäöÅÄÖæøÆØüÜ]+")

RUNS_FILE = "runs.jsonl"


def safe_name(name: str) -> str:
    """Keep only the final path component and harmless characters (no traversal via uploaded filenames)."""
    base = Path(name.replace("\\", "/")).name.strip(". ") or "file"
    return _SAFE.sub("_", base)[:150]


def _is_real_dir(path: Path) -> bool:
    return path.is_dir() and not path.is_symlink()


def _private_dirs(path: Path, root: Path) -> None:
    """Create ``path`` and make every directory from ``root`` down owner-only (mkdir's mode is umask-masked)."""
    path.mkdir(parents=True, exist_ok=True)
    root = root.resolve()
    for d in [path.resolve(), *path.resolve().parents]:
        if d == root.parent or root not in [d, *d.parents]:
            break
        d.chmod(0o700)


def _write(path: Path, data: bytes, root: Path | None = None) -> None:
    """Write a temp file next to ``path`` (mode 0600), then rename it into place: readers and concurrent writers of
    the same job never see a half-written file; the last complete write wins."""
    _private_dirs(path.parent, root or path.parent)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


class FsArtifactStore:
    def __init__(self, root: Path | str) -> None:
        self.root = Path(root)

    def _name(self, job_id: str, name: str) -> Path:
        """Where an artifact goes. The last part is always a file name, so ``raw/..`` is not the folder itself."""
        *folders, last = name.split("/")
        parts = [safe_name(p) for p in folders if p not in ("", ".", "..")]
        return self.root.joinpath(safe_name(job_id), *parts, safe_name(last))

    def _path(self, job_id: str, name: str) -> Path:
        path = self._name(job_id, name)
        if self.root.resolve() / safe_name(job_id) not in path.resolve().parents:
            raise ValueError(f"refusing to write outside {self.root}")
        return path

    def find_job(self, idempotency_key: str) -> str | None:
        job_id = idempotency_key[:16]
        return job_id if (self.root / job_id / "metadata.json").exists() else None

    def save_bytes(self, job_id: str, name: str, data: bytes) -> str:
        path = self._path(job_id, name)
        _write(path, data, self.root)
        return str(path)

    def save_text(self, job_id: str, name: str, text: str) -> str:
        return self.save_bytes(job_id, name, text.encode("utf-8"))

    def load_text(self, job_id: str, name: str) -> tuple[str, str] | None:
        path = self._path(job_id, name)
        try:
            return path.read_text(encoding="utf-8"), str(path)
        except FileNotFoundError:
            return None

    def discard(self, job_id: str, folders: Sequence[str], *, keep: Collection[str]) -> None:
        if (self.root / safe_name(job_id)).is_symlink():
            raise ValueError(f"refusing to delete outside {self.root}")
        wanted = {self._name(job_id, name) for name in keep}
        for top in (self._name(job_id, folder) for folder in folders):
            if not _is_real_dir(top):
                top.unlink(missing_ok=True)
                continue
            for path in top.rglob("*"):
                if path not in wanted and not _is_real_dir(path) and not path.name.startswith("."):
                    path.unlink(missing_ok=True)

    @contextmanager
    def lock(self, job_id: str) -> Iterator[None]:
        """Hold the job's files against every other run of it. The lock file is in the root, so it is no artifact."""
        _private_dirs(self.root, self.root)
        with job_lock(self.root / f".{safe_name(job_id)}.lock") as against_processes:
            if against_processes:
                self._remove_temp_files(job_id)
            yield

    def _remove_temp_files(self, job_id: str) -> None:
        job = self.root / safe_name(job_id)
        if not _is_real_dir(job):
            return
        with contextlib.suppress(OSError):
            for path in job.rglob("*"):
                if _TEMP.fullmatch(path.name) and path.is_file() and not path.is_symlink():
                    path.unlink(missing_ok=True)

    def append_run(self, record: dict[str, Any]) -> None:
        _private_dirs(self.root, self.root)
        fd = os.open(self.root / RUNS_FILE, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        with os.fdopen(fd, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")


class RebuildStore(FsArtifactStore):
    """Never changes the files ``source``, the job folder being rebuilt, was read from: a rebuild with the same key
    writes its outputs into that folder, and its ``debug/`` pages may be edited by hand."""

    INPUTS = ("raw", "debug")

    def __init__(self, root: Path | str, source: Path) -> None:
        super().__init__(root)
        self._source = source.resolve()

    def save_bytes(self, job_id: str, name: str, data: bytes) -> str:
        if name.split("/")[0] in self.INPUTS and self._is_source(job_id):
            return str(self._path(job_id, name))
        return super().save_bytes(job_id, name, data)

    def discard(self, job_id: str, folders: Sequence[str], *, keep: Collection[str]) -> None:
        changeable = [f for f in folders if f not in self.INPUTS] if self._is_source(job_id) else folders
        super().discard(job_id, changeable, keep=keep)

    def _is_source(self, job_id: str) -> bool:
        return (self.root / safe_name(job_id)).resolve() == self._source
