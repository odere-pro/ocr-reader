from __future__ import annotations

import os
import shutil
import socket
import tempfile
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, contextmanager
from pathlib import Path

import pytest

from ops.secure import OsPathStat, PathStat, SecureConfig, SecureError, SocketInfo, check_socket, codes
from ops.secure.fakes import FakePathStat

pytestmark = pytest.mark.req("REQ-23")

UID, GID = os.getuid(), os.getgid()
CONFIG = SecureConfig(socket_uid=UID, socket_gid=GID)
Made = Callable[[int, str], AbstractContextManager[tuple[PathStat, str]]]


@contextmanager
def _real(mode: int, what: str) -> Iterator[tuple[PathStat, str]]:
    folder = Path(tempfile.mkdtemp(prefix="ops"))
    path = folder / "s.sock"
    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        if what == "socket":
            server.bind(str(path))
            path.chmod(mode)
        elif what == "file":
            path.write_bytes(b"")
            path.chmod(mode)
        yield OsPathStat(), str(path)
    finally:
        server.close()
        shutil.rmtree(folder)


@contextmanager
def _fake(mode: int, what: str) -> Iterator[tuple[PathStat, str]]:
    info = SocketInfo(mode=mode, uid=UID, gid=GID, is_socket=what == "socket")
    yield FakePathStat({} if what == "missing" else {"s.sock": info}), "s.sock"


KINDS: dict[str, Made] = {"fake": _fake, "real": _real}


@pytest.mark.parametrize("kind", sorted(KINDS))
@pytest.mark.parametrize("mode", [0o660, 0o600, 0o640])
def test_a_socket_of_mode_0660_or_stricter_passes(kind: str, mode: int) -> None:
    with KINDS[kind](mode, "socket") as (stat, path):
        assert check_socket(path, CONFIG, stat).mode == mode


@pytest.mark.parametrize("kind", sorted(KINDS))
@pytest.mark.parametrize(("mode", "what"), [(0o666, "socket"), (0o662, "socket"), (0o600, "file"), (0o600, "missing")])
def test_a_wider_mode_a_file_or_no_socket_is_refused(kind: str, mode: int, what: str) -> None:
    with KINDS[kind](mode, what) as (stat, path), pytest.raises(SecureError) as caught:
        check_socket(path, CONFIG, stat)
    assert caught.value.code == codes.SOCKET_REFUSED


@pytest.mark.parametrize("kind", sorted(KINDS))
@pytest.mark.parametrize("config", [SecureConfig(socket_uid=UID + 1), SecureConfig(socket_gid=GID + 1)])
def test_a_socket_of_another_owner_or_group_is_refused(kind: str, config: SecureConfig) -> None:
    with KINDS[kind](0o660, "socket") as (stat, path), pytest.raises(SecureError) as caught:
        check_socket(path, config, stat)
    assert caught.value.code == codes.SOCKET_REFUSED
