"""The switch of the Inspector container: two small files on a volume that only it and the dashboard have.

The other side can run any command, so what it writes is not trusted: a plain, small, fresh file with a known word."""

from __future__ import annotations

import json
import os
import shutil
import stat
import tempfile
import time
from pathlib import Path

STATES = frozenset({"off", "starting", "on", "failed"})
MAX_STATUS_BYTES = 1024
PENDING_S = 15.0  # a click is forgotten after this
RETRY_S = 3.0  # a failure may be of the start before
STATUS_MAX_AGE_S = 10.0  # the service writes it every second


def _read_small(path: Path) -> str | None:
    """The text of a small, fresh, plain file; None for anything else. Never follows a link, never waits for a pipe."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        return None
    try:
        info = os.fstat(fd)
        fresh = abs(time.time() - info.st_mtime) < STATUS_MAX_AGE_S
        if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_STATUS_BYTES or not fresh:
            return None
        return os.read(fd, MAX_STATUS_BYTES).decode("utf-8", "replace")
    except OSError:
        return None
    finally:
        os.close(fd)


class FileSwitch:
    """``InspectorSwitch``."""

    def __init__(self, folder: Path) -> None:
        self.request, self.status = folder / "inspector.json", folder / "status.json"
        self._asked: tuple[bool, float] | None = None  # what, and when

    def state(self) -> str:
        try:
            found = json.loads(_read_small(self.status) or "")
        except ValueError:
            return "unavailable"
        state = found.get("state") if isinstance(found, dict) else None
        if not isinstance(state, str) or state not in STATES:
            return "unavailable"
        return self._pending(state) or state

    def _pending(self, state: str) -> str:
        """What was asked a moment ago and is not done yet. Forgotten after a while: the service may have restarted."""
        if self._asked is None:
            return ""
        on, age = self._asked[0], time.monotonic() - self._asked[1]
        if on and (state == "off" or (state == "failed" and age < RETRY_S)) and age < PENDING_S:
            return "starting"
        if not on and state != "off" and age < PENDING_S:
            return "stopping"
        return ""

    def turn_on(self) -> None:
        self._ask(True)

    def turn_off(self) -> None:
        self._ask(False)

    def _ask(self, on: bool) -> None:
        fd, temp = tempfile.mkstemp(dir=self.request.parent)  # mode 0600
        try:
            with os.fdopen(fd, "w") as handle:
                json.dump({"on": on}, handle)
            if self.request.is_dir() and not self.request.is_symlink():
                shutil.rmtree(self.request)  # planted: it would refuse every click
            os.replace(temp, self.request)  # replaces a planted link, never writes through it
        except OSError:
            os.unlink(temp)
            raise
        self._asked = on, time.monotonic()
