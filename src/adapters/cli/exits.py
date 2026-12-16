from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType

from domain.kernel.errors import (
    CONFIG_FAULTS,
    CONTENT_FAULTS,
    INPUT_FAULTS,
    INTERNAL_FAULTS,
    MODEL_FAULTS,
    STORAGE_FAULTS,
    Code,
    code_of,
)

EXIT_INTERNAL = 1
EXIT_BAD_FILE = 3
EXIT_UNREADABLE = 4
EXIT_MODEL = 5
EXIT_USAGE = 64
EXIT_CONFIG = 78
EXIT_TIMEOUT = 124
EXIT_CANCELLED = 130

EXIT_CODES: Mapping[Code, int] = MappingProxyType(
    {
        **dict.fromkeys(INPUT_FAULTS, EXIT_BAD_FILE),
        Code.INVALID_REQUEST: EXIT_USAGE,
        **dict.fromkeys(CONTENT_FAULTS, EXIT_UNREADABLE),
        **dict.fromkeys(MODEL_FAULTS, EXIT_MODEL),
        Code.TIMEOUT: EXIT_TIMEOUT,
        Code.CANCELLED: EXIT_CANCELLED,
        **dict.fromkeys(STORAGE_FAULTS | INTERNAL_FAULTS, EXIT_INTERNAL),
        **dict.fromkeys(CONFIG_FAULTS, EXIT_CONFIG),
    }
)


def exit_code_for(code: str | None) -> int:
    return EXIT_CODES[code_of(code)]
