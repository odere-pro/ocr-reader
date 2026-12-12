"""One connection on a Unix socket, for a host app that runs in a container itself.

The container ends with the connection and Docker starts a new one, so nothing of one connection reaches the next. A
parser that a file took over can stay and listen again: it runs as the owner of the socket folder. No network is opened:
the container runs with ``network_mode: none``.

``SOCKET_UMASK`` lets the owner and the group connect. The socket file is removed because nobody waits on a
socket that no one accepts from. The files keep the connection open.
"""

from __future__ import annotations

import contextlib
import os
import socket
import stat
from pathlib import Path
from typing import BinaryIO

SOCKET_UMASK = 0o117


def accept_one(path: Path) -> tuple[BinaryIO, BinaryIO]:
    """Listen on ``path``, take one connection and stop listening. (source, sink) of that connection."""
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
