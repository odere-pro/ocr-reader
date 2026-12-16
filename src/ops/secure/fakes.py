from __future__ import annotations

from collections.abc import Mapping

from ops.secure.codes import SOCKET_REFUSED
from ops.secure.errors import SecureError
from ops.secure.ports import SocketInfo


class FakePathStat:
    def __init__(self, infos: Mapping[str, SocketInfo]) -> None:
        self.infos = dict(infos)
        self.asked: list[str] = []

    def stat(self, path: str) -> SocketInfo:
        self.asked.append(path)
        if path not in self.infos:
            raise SecureError(SOCKET_REFUSED)
        return self.infos[path]
