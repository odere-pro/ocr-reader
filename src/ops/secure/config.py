from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, fields

from ops.secure.codes import BAD_CONFIG
from ops.secure.errors import SecureError
from ops.secure.hosts import is_loopback_host

DEFAULT_HOSTS = frozenset({"127.0.0.1", "::1", "localhost"})
DEFAULT_MAX_BODY_BYTES = 50 * 1024 * 1024
DEFAULT_MAX_FRAME_BYTES = 256 * 1024 * 1024
DEFAULT_SOCKET_MODE = 0o660
WIDEST_SOCKET_MODE = 0o660


def _is_count(value: object) -> bool:
    return type(value) is int and value > 0


def _is_id(value: object) -> bool:
    return value is None or (type(value) is int and value >= 0)


def _hosts(value: object) -> frozenset[str]:
    if isinstance(value, str) or not isinstance(value, list | tuple | set | frozenset):
        raise SecureError(BAD_CONFIG)
    if not all(isinstance(host, str) for host in value):
        raise SecureError(BAD_CONFIG)
    return frozenset(host.strip().strip("[]").lower() for host in value)


@dataclass(frozen=True)
class SecureConfig:
    allowed_hosts: frozenset[str] = DEFAULT_HOSTS
    max_body_bytes: int = DEFAULT_MAX_BODY_BYTES
    max_frame_bytes: int = DEFAULT_MAX_FRAME_BYTES
    socket_mode: int = DEFAULT_SOCKET_MODE
    socket_uid: int | None = None
    socket_gid: int | None = None

    def __post_init__(self) -> None:
        if not self.allowed_hosts or not all(is_loopback_host(host) for host in self.allowed_hosts):
            raise SecureError(BAD_CONFIG)
        if not (_is_count(self.max_body_bytes) and _is_count(self.max_frame_bytes)):
            raise SecureError(BAD_CONFIG)
        if type(self.socket_mode) is not int or self.socket_mode & ~WIDEST_SOCKET_MODE:
            raise SecureError(BAD_CONFIG)
        if not (_is_id(self.socket_uid) and _is_id(self.socket_gid)):
            raise SecureError(BAD_CONFIG)

    @classmethod
    def from_mapping(cls, mapping: Mapping[str, object]) -> SecureConfig:
        names = {f.name for f in fields(cls)}
        if set(mapping) - names:
            raise SecureError(BAD_CONFIG)
        given = {name: mapping[name] for name in names if name in mapping}
        if "allowed_hosts" in given:
            given["allowed_hosts"] = _hosts(given["allowed_hosts"])
        return cls(**given)  # type: ignore[arg-type]
