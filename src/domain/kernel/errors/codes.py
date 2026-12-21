from __future__ import annotations

from collections.abc import Mapping
from enum import StrEnum
from types import MappingProxyType


class Code(StrEnum):
    UNSUPPORTED_FILE = "unsupported_file"
    FILE_TOO_LARGE = "file_too_large"
    EMPTY_FILE = "empty_file"
    ENCRYPTED_FILE = "encrypted_file"
    MODEL_UNAVAILABLE = "model_unavailable"
    UNTRUSTED_SERVER = "untrusted_server"
    MODEL_ERROR = "model_error"
    OCR_FAILED = "ocr_failed"
    NO_TABLE_FOUND = "no_table_found"
    MAPPING_FAILED = "mapping_failed"
    TIMEOUT = "timeout"
    CANCELLED = "cancelled"
    INVALID_REQUEST = "invalid_request"
    STORAGE_ERROR = "storage_error"
    CONFIGURATION = "configuration"
    PROTOCOL_MISMATCH = "protocol_mismatch"
    MODEL_ROUTE_REFUSED = "model_route_refused"
    MODEL_KEY_MISSING = "model_key_missing"
    MODEL_NOT_EVALUATED = "model_not_evaluated"
    INTERNAL = "internal"


INPUT_FAULTS = frozenset(
    {Code.EMPTY_FILE, Code.FILE_TOO_LARGE, Code.UNSUPPORTED_FILE, Code.ENCRYPTED_FILE, Code.INVALID_REQUEST}
)
CONTENT_FAULTS = frozenset({Code.NO_TABLE_FOUND, Code.MAPPING_FAILED, Code.OCR_FAILED})
MODEL_FAULTS = frozenset({Code.MODEL_UNAVAILABLE, Code.UNTRUSTED_SERVER, Code.MODEL_ERROR})
JOB_FAULTS = frozenset({Code.TIMEOUT, Code.CANCELLED})
STORAGE_FAULTS = frozenset({Code.STORAGE_ERROR})
CONFIG_FAULTS = frozenset(
    {
        Code.CONFIGURATION,
        Code.PROTOCOL_MISMATCH,
        Code.MODEL_ROUTE_REFUSED,
        Code.MODEL_KEY_MISSING,
        Code.MODEL_NOT_EVALUATED,
    }
)
INTERNAL_FAULTS = frozenset({Code.INTERNAL})

FAULT_GROUPS: Mapping[str, frozenset[Code]] = MappingProxyType(
    {
        "input": INPUT_FAULTS,
        "content": CONTENT_FAULTS,
        "model": MODEL_FAULTS,
        "job": JOB_FAULTS,
        "storage": STORAGE_FAULTS,
        "config": CONFIG_FAULTS,
        "internal": INTERNAL_FAULTS,
    }
)


def code_of(value: str | None) -> Code:
    return Code(value) if value in frozenset(Code) else Code.INTERNAL
