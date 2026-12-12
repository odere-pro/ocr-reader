from __future__ import annotations

import contextlib
import os
import socket
import stat
from pathlib import Path
from typing import BinaryIO

SOCKET_UMASK = 0o117


def accept_one(path: Path) -> tuple[BinaryIO, BinaryIO]:
    _remove_old(path)
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as listener:
        before = os.umask(SOCKET_UMASK)
        try:
            listener.bind(str(path))
        finally:
            os.umask(before)
        listener.listen(1)
        connection, _ = listener.accept()
    with contextlib.suppress(OSError):
        path.unlink()
    with connection:
        return connection.makefile("rb"), connection.makefile("wb")


def _remove_old(path: Path) -> None:
    with contextlib.suppress(FileNotFoundError):
        if stat.S_ISSOCK(path.lstat().st_mode):
            path.unlink()
