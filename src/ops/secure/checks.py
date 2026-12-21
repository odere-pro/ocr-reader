from __future__ import annotations

import os
import stat
from urllib.parse import urlparse

from ops.secure.codes import HOST_REFUSED, SOCKET_REFUSED, TOO_LARGE
from ops.secure.config import SecureConfig
from ops.secure.errors import SecureError
from ops.secure.hosts import is_loopback_host
from ops.secure.ports import PathStat, SocketInfo

URL_SCHEMES = frozenset({"http", "https"})


def require_local_url(url: str, config: SecureConfig) -> str:
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme not in URL_SCHEMES or host not in config.allowed_hosts or not is_loopback_host(host):
        raise SecureError(HOST_REFUSED)
    return url


def check_body(size: int, config: SecureConfig) -> None:
    if size > config.max_body_bytes:
        raise SecureError(TOO_LARGE)


def check_frame(size: int, config: SecureConfig) -> None:
    if size > config.max_frame_bytes:
        raise SecureError(TOO_LARGE)


def _wrong_owner(info: SocketInfo, config: SecureConfig) -> bool:
    uid_wrong = config.socket_uid is not None and info.uid != config.socket_uid
    gid_wrong = config.socket_gid is not None and info.gid != config.socket_gid
    return uid_wrong or gid_wrong


def check_socket(path: str, config: SecureConfig, stats: PathStat) -> SocketInfo:
    info = stats.stat(path)
    too_wide = info.mode & ~config.socket_mode & 0o7777
    if not info.is_socket or too_wide or _wrong_owner(info, config):
        raise SecureError(SOCKET_REFUSED)
    return info


class OsPathStat:
    def stat(self, path: str) -> SocketInfo:
        try:
            found = os.stat(path)
        except OSError as exc:
            raise SecureError(SOCKET_REFUSED) from exc
        return SocketInfo(
            mode=stat.S_IMODE(found.st_mode),
            uid=found.st_uid,
            gid=found.st_gid,
            is_socket=stat.S_ISSOCK(found.st_mode),
        )
