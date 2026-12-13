from __future__ import annotations

import contextlib
import os
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from application.runs import job_scope

try:
    import fcntl
except ImportError:
    fcntl = None

POLL_S = 0.05
_process_lock = threading.Lock()


def _flock(fd: int) -> bool | None:
    assert fcntl is not None  # noqa: S101
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return False
    except OSError:
        return None
    return True


def _is_current(fd: int, path: Path) -> bool:
    try:
        return os.path.samestat(os.fstat(fd), os.lstat(path))
    except OSError:
        return False


def _take(path: Path) -> int | None:
    while True:
        fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        locked = _flock(fd)
        if locked and _is_current(fd, path):
            return fd
        os.close(fd)
        if locked is None:
            return None
        job_scope.check()
        time.sleep(POLL_S)


def _remove(path: Path) -> None:
    with contextlib.suppress(OSError):
        os.unlink(path)


@contextmanager
def job_lock(path: Path) -> Iterator[bool]:
    fd = _take(path) if fcntl is not None else None
    if fd is not None:
        try:
            yield True
        finally:
            _remove(path)
            os.close(fd)
        return
    while not _process_lock.acquire(timeout=POLL_S):
        job_scope.check()
    try:
        yield False
    finally:
        _process_lock.release()
