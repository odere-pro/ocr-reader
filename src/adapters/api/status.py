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

HTTP_STATUS: Mapping[Code, int] = MappingProxyType(
    {
        **dict.fromkeys(INPUT_FAULTS, 400),
        Code.FILE_TOO_LARGE: 413,
        Code.UNSUPPORTED_FILE: 415,
        Code.ENCRYPTED_FILE: 422,
        **dict.fromkeys(CONTENT_FAULTS, 422),
        **dict.fromkeys(MODEL_FAULTS, 503),
        Code.MODEL_ERROR: 502,
        Code.TIMEOUT: 504,
        Code.CANCELLED: 499,
        **dict.fromkeys(STORAGE_FAULTS | CONFIG_FAULTS | INTERNAL_FAULTS, 500),
    }
)


def http_status_for(code: str | None) -> int:
    return HTTP_STATUS[code_of(code)]
