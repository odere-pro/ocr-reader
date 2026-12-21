from __future__ import annotations

HOST_REFUSED = "configuration"
SOCKET_REFUSED = "configuration"
BAD_CONFIG = "configuration"
TOO_LARGE = "file_too_large"

CODES = frozenset({HOST_REFUSED, SOCKET_REFUSED, BAD_CONFIG, TOO_LARGE})
