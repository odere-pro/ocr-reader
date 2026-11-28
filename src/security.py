"""Keep every document on this machine.

Two layers:
- ``require_loopback_url`` refuses any model endpoint that is not on loopback.
- ``install_network_guard`` patches the socket module so that, for the whole
  process, any attempt to resolve or connect to a non-loopback address raises
  ``NetworkBlockedError``. This also covers libraries we do not control.
"""

from __future__ import annotations

import ipaddress
import os
import re
import socket
import subprocess
from typing import Any
from urllib.parse import urlparse

LOOPBACK_NAMES = {"localhost", "localhost.localdomain", "ip6-localhost", "ip6-loopback"}

# Env vars some ML libraries read; set so nothing tries to phone home.
OFFLINE_ENV = {
    "HF_HUB_OFFLINE": "1",
    "TRANSFORMERS_OFFLINE": "1",
    "HF_DATASETS_OFFLINE": "1",
    "DO_NOT_TRACK": "1",
    "ANONYMIZED_TELEMETRY": "False",
}


class NetworkBlockedError(RuntimeError):
    """Raised when something tries to reach a non-loopback address."""


def is_loopback_host(host: str | bytes | None) -> bool:
    if host is None:
        return False
    if isinstance(host, bytes):
        host = host.decode("ascii", "ignore")
    host = str(host).strip().strip("[]").lower()
    if host in LOOPBACK_NAMES:
        return True
    # Drop an IPv6 zone id such as "::1%lo0".
    host = host.split("%", 1)[0]
    try:
        addr = ipaddress.ip_address(host)
    except ValueError:
        return False
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped is not None:
        return addr.ipv4_mapped.is_loopback
    return addr.is_loopback


def require_loopback_url(url: str) -> str:
    """Return ``url`` unchanged if it points at this machine, else raise."""
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise NetworkBlockedError(f"Invalid model endpoint URL: {url!r}")
    if not is_loopback_host(parsed.hostname):
        raise NetworkBlockedError(
            f"Refusing model endpoint {url!r}: only localhost / 127.0.0.1 / ::1 are allowed, "
            "so documents never leave this machine."
        )
    return url


_originals: dict[str, Any] = {}


def _check_address(sock: socket.socket, address: Any) -> None:
    if sock.family in (socket.AF_INET, socket.AF_INET6):
        host = address[0] if isinstance(address, tuple) else address
        if not is_loopback_host(host):
            raise NetworkBlockedError(f"Blocked network connection to {host!r} (offline mode)")


def install_network_guard() -> None:
    """Block all non-loopback DNS lookups and connections in this process."""
    if _originals:
        return
    for key, value in OFFLINE_ENV.items():
        os.environ.setdefault(key, value)

    _originals["getaddrinfo"] = socket.getaddrinfo
    _originals["connect"] = socket.socket.connect
    _originals["connect_ex"] = socket.socket.connect_ex

    def guarded_getaddrinfo(host, *args, **kwargs):  # type: ignore[no-untyped-def]
        # host=None means "local wildcard" (used for binding) and is allowed.
        if host is not None and not is_loopback_host(host):
            raise NetworkBlockedError(f"Blocked DNS lookup for {host!r} (offline mode)")
        return _originals["getaddrinfo"](host, *args, **kwargs)

    def guarded_connect(self, address):  # type: ignore[no-untyped-def]
        _check_address(self, address)
        return _originals["connect"](self, address)

    def guarded_connect_ex(self, address):  # type: ignore[no-untyped-def]
        _check_address(self, address)
        return _originals["connect_ex"](self, address)

    socket.getaddrinfo = guarded_getaddrinfo  # type: ignore[assignment]
    socket.socket.connect = guarded_connect  # type: ignore[method-assign]
    socket.socket.connect_ex = guarded_connect_ex  # type: ignore[method-assign]


def uninstall_network_guard() -> None:
    if not _originals:
        return
    socket.getaddrinfo = _originals.pop("getaddrinfo")
    socket.socket.connect = _originals.pop("connect")  # type: ignore[method-assign]
    socket.socket.connect_ex = _originals.pop("connect_ex")  # type: ignore[method-assign]


def network_guard_active() -> bool:
    return bool(_originals)


# ---------------------------------------------------------------------------- who is really on the model port

DEFAULT_ALLOWED_SERVERS = ("ollama", "llama-server", "llama-cpp-server", "LM Studio", "lms", "mlx_lm.server")
LOOKUP_TIMEOUT_S = 5.0  # each lsof or ps call


def port_owner(port: int) -> list[str]:
    """Command paths of the processes listening on 127.0.0.1/::1:<port> (macOS/Linux via lsof).

    Returns [] when nothing listens; raises FileNotFoundError when lsof isn't available.
    """
    import shutil

    lsof = shutil.which("lsof") or "/usr/sbin/lsof"
    out = subprocess.run(  # noqa: S603  # fixed argv, no shell; lsof path resolved above
        [lsof, "-nP", f"-iTCP:{port}", "-sTCP:LISTEN", "-Fp"], capture_output=True, text=True, timeout=LOOKUP_TIMEOUT_S
    ).stdout
    pids = sorted({line[1:] for line in out.splitlines() if line.startswith("p")})
    commands = []
    for pid in pids:
        ps = subprocess.run(  # noqa: S603  # fixed argv, no shell; pid comes from lsof output
            ["ps", "-o", "comm=", "-p", pid],  # noqa: S607  # ps from PATH on any unix
            capture_output=True,
            text=True,
            timeout=LOOKUP_TIMEOUT_S,
        ).stdout
        if ps.strip():
            commands.append(ps.strip())
    return commands


def is_allowed_server(command: str, allowed: tuple[str, ...] = DEFAULT_ALLOWED_SERVERS) -> bool:
    """Program name (or the .app bundle it lives in) is a known local model server. "/usr/bin/ssh" never is."""
    names = [command.rsplit("/", 1)[-1].lower()]
    names += [m.lower() for m in re.findall(r"([^/]+)\.app/", command)]
    return any(n == a.lower() or n.startswith(a.lower()) for a in allowed for n in names)


def check_model_server(url: str, allowed: tuple[str, ...] = DEFAULT_ALLOWED_SERVERS) -> str | None:
    """Refuse a model port served by anything but a local model server: an SSH LocalForward or any other relay on
    127.0.0.1 would pass the loopback check while sending documents to another machine.

    Returns the listening command (for metadata), or None if it can't be determined (no lsof, nothing listening).
    """
    from urllib.parse import urlparse

    from domain.errors import UntrustedServer

    parsed = urlparse(url)
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    try:
        owners = port_owner(port)
    except (OSError, subprocess.SubprocessError):
        return None
    bad = [c for c in owners if not is_allowed_server(c, allowed)]
    if bad:
        raise UntrustedServer(
            f"port {port} is served by {bad[0]!r}, not a local model server; refusing so documents stay on this "
            f"machine (allowed: {', '.join(allowed)})"
        )
    return owners[0] if owners else None
