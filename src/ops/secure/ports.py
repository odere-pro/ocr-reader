from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class SocketInfo:
    mode: int
    uid: int
    gid: int
    is_socket: bool


class PathStat(Protocol):
    def stat(self, path: str) -> SocketInfo: ...
