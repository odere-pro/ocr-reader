"""What the dashboard is told by the process that starts it: addresses, the config, and the two things it may ask.

``config`` holds a ``ReaderConfig``. ``check_model`` is None when there is no model to ask. ``inspector`` is
None when the inspector cannot be turned on from here.
"""

from __future__ import annotations

import socket
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol
from urllib.parse import urlsplit

PROBE_S = 0.5


class InspectorSwitch(Protocol):
    """Turns the MCP Inspector on and off."""

    def state(self) -> str:
        """``off``, ``starting``, ``on``, ``stopping``, ``failed`` or ``unavailable``."""
        ...

    def turn_on(self) -> None: ...

    def turn_off(self) -> None: ...


def local_url(port: str | None, default: int, path: str) -> str:
    """An address on this computer. A port that is no port is ignored, so it can never change the host."""
    number = int(port) if port and port.isascii() and port.isdigit() and 0 < int(port) < 65536 else default
    return f"http://127.0.0.1:{number}{path}"


def listens(url: str) -> bool:
    """True when something answers on the port of this fixed, local address."""
    at = urlsplit(url)
    try:
        with socket.create_connection((at.hostname or "", at.port or 80), timeout=PROBE_S):
            return True
    except OSError:
        return False


@dataclass(frozen=True)
class DashboardContext:
    api_docs: str = "http://127.0.0.1:8000/docs"
    config: Any = None
    config_source: str = ""
    config_change: str = "Change them in the config file and restart the servers."
    check_model: Callable[[], tuple[bool, str]] | None = None
    inspector: InspectorSwitch | None = None
    inspector_url: str = "http://127.0.0.1:6274/"
