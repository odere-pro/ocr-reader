"""Non-blocking run-store decorator: one writer thread drains a bounded queue into a ``SqliteRunStore``.

The lock guards the counters and the closed flag. Telemetry must never kill the writer. The stop marker blocks
only while the writer drains a full queue.
"""

from __future__ import annotations

import copy
import logging
import queue
import threading
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    import sqlite3

    from adapters.telemetry.sqlite import SqliteRunStore

_STOP = object()
_log = logging.getLogger("ocr_reader")


class AsyncRunStore:
    """Non-blocking ``EventSink`` + ``RunRecorder`` decorator: one writer thread drains a bounded queue into ``inner``.

    A locked database (dashboard, second process) stalls only the writer thread, never a parse. When the queue is
    full, or the store is closed, the item is dropped; write errors count in ``failed``.
    ``close`` flushes everything queued, then closes ``inner``.
    """

    def __init__(self, inner: SqliteRunStore, *, maxsize: int = 1000) -> None:
        self.inner = inner
        self.failed = 0
        self._q: queue.Queue[Any] = queue.Queue(maxsize=maxsize)
        self._lock = threading.Lock()
        self._closed = False
        self._thread = threading.Thread(target=self._run, name="ocr-run-store-writer", daemon=True)
        self._thread.start()

    @property
    def _conn(self) -> sqlite3.Connection:
        """The wrapped store's connection (lifecycle tests check it is closed)."""
        return self.inner._conn

    def _run(self) -> None:
        while (item := self._q.get()) is not _STOP:
            fn, args, kwargs = item
            try:
                fn(*args, **kwargs)
            except Exception:
                with self._lock:
                    self.failed += 1
                _log.warning("run store write failed", exc_info=True)
            finally:
                self._q.task_done()
        self._q.task_done()

    def flush(self) -> None:
        """Block until every queued write is committed. Readers call this so a finished run is always visible."""
        self._q.join()

    def _put(self, fn: Any, *args: Any, **kwargs: Any) -> None:
        with self._lock:
            if not self._closed:
                try:
                    self._q.put_nowait((fn, args, kwargs))
                    return
                except queue.Full:
                    pass

    def emit(self, event: str, **fields: Any) -> None:
        self._put(self.inner.emit, event, **fields)

    def record_run(self, meta: dict[str, Any]) -> None:
        self._put(self.inner.record_run, copy.deepcopy(meta))

    def add_run(self, meta: dict[str, Any]) -> bool:
        """Written at once, after what is queued: the caller is told whether it was stored."""
        self.flush()
        return self.inner.add_run(meta)

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
        self._q.put(_STOP)
        self._thread.join()
        self.inner.close()
