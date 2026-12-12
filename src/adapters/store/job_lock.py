"""One holder per lock file, across threads and processes: an OS lock the kernel drops when the holder dies.

Lock order: taken only to store a finished job, after its last model call, so never together with the model gate.

``POLL_S`` is how often a waiter looks at its job's deadline and cancel. Where the file system has no locks,
one process lock serves every job of the process. The lock file stays without locks, because nobody can tell
whether another process holds it. A held lock removes its file, so a waiter that opened this file sees it is
gone and opens the next one.
"""

from __future__ import annotations

import contextlib
import os
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from application import job_scope

try:
    import fcntl
except ImportError:
    fcntl = None

POLL_S = 0.05
_process_lock = threading.Lock()


def _flock(fd: int) -> bool | None:
    """True: locked. False: another holder has it. None: this file system has no locks."""
    assert fcntl is not None  # noqa: S101  # type narrowing; checked by the caller
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return False
    except OSError:
        return None
    return True


def _is_current(fd: int, path: Path) -> bool:
    """False when the holder before us removed the file we had opened."""
    try:
        return os.path.samestat(os.fstat(fd), os.lstat(path))
    except OSError:
        return False


def _take(path: Path) -> int | None:
    """The open, locked file; None where the file system has no locks. A waiter asks its job's scope."""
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
    """Hold the lock at ``path``. Yields whether it holds against other processes too, not only other threads."""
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
