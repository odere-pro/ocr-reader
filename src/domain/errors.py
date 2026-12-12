from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Literal

ErrorCode = Literal[
    "unsupported_file",
    "file_too_large",
    "empty_file",
    "encrypted_file",
    "model_unavailable",
    "untrusted_server",
    "model_error",
    "ocr_failed",
    "no_table_found",
    "mapping_failed",
    "timeout",
    "cancelled",
    "invalid_request",
    "storage_error",
    "configuration",
    "internal",
]


@dataclass(frozen=True)
class ErrorSpec:
    exit_code: int
    http_status: int
    hint: str
    retryable: bool = False
    retry_after_s: int | None = None


ERROR_SPECS: Mapping[str, ErrorSpec] = MappingProxyType(
    {
        "empty_file": ErrorSpec(3, 400, "The file is empty: send the statement file itself."),
        "file_too_large": ErrorSpec(3, 413, "The file is over the size limit: split it or send fewer pages."),
        "unsupported_file": ErrorSpec(
            3, 415, "Unsupported file type: send PDF, PNG/JPEG, XLSX/XLS/ODS, CSV, TXT, CAMT.053, OFX or MT940."
        ),
        "encrypted_file": ErrorSpec(
            3, 422, "The PDF is password-protected: remove the password (print to a new PDF) and send it again."
        ),
        "no_table_found": ErrorSpec(
            4, 422, "No transaction table was found: check it is a bank statement, or pass the pages that hold it."
        ),
        "mapping_failed": ErrorSpec(
            4, 422, "The columns could not be mapped: enable use_agents, or add a recipe for this layout."
        ),
        "ocr_failed": ErrorSpec(4, 422, "The pages could not be read: send a sharper scan (300 dpi) or a digital PDF."),
        "model_unavailable": ErrorSpec(
            5, 503, "The local model server is not reachable: start it and retry.", retryable=True, retry_after_s=5
        ),
        "untrusted_server": ErrorSpec(
            5, 503, "The model port is served by an unknown process: run a local model server on it."
        ),
        "model_error": ErrorSpec(
            5, 502, "The model answered with something unusable: retry, or try another model.", retryable=True
        ),
        "timeout": ErrorSpec(
            124, 504, "The job hit its time limit: raise timeout_s or send fewer pages.", retryable=True
        ),
        "cancelled": ErrorSpec(130, 499, "The caller cancelled the job: send it again to rerun."),
        "invalid_request": ErrorSpec(64, 400, "The request is invalid: check the arguments against the schema."),
        "storage_error": ErrorSpec(
            1, 500, "Results could not be stored: check disk space and permissions.", retryable=True
        ),
        "configuration": ErrorSpec(78, 500, "The service is misconfigured: check the config file and adapters."),
        "internal": ErrorSpec(1, 500, "Unexpected error: report it with the run_id."),
    }
)


def spec_for(code: str | None) -> ErrorSpec:
    return ERROR_SPECS.get(code or "internal", ERROR_SPECS["internal"])


class OcrReaderError(Exception):
    code: ErrorCode = "internal"

    def __init__(self, message: str, *, code: ErrorCode | None = None) -> None:
        super().__init__(message)
        if code:
            self.code = code

    @property
    def spec(self) -> ErrorSpec:
        return spec_for(self.code)

    def to_dict(self) -> dict[str, object]:
        return {"code": self.code, "message": str(self), "hint": self.spec.hint, "retryable": self.spec.retryable}


class InternalError(OcrReaderError):
    code: ErrorCode = "internal"


class UnsupportedFile(OcrReaderError):
    code: ErrorCode = "unsupported_file"


class FileTooLarge(OcrReaderError):
    code: ErrorCode = "file_too_large"


class EmptyFile(OcrReaderError):
    code: ErrorCode = "empty_file"


class EncryptedFile(OcrReaderError):
    code: ErrorCode = "encrypted_file"


class ModelUnavailable(OcrReaderError):
    code: ErrorCode = "model_unavailable"


class UntrustedServer(OcrReaderError):
    code: ErrorCode = "untrusted_server"


class ModelCallFailed(OcrReaderError):
    code: ErrorCode = "model_error"


class NoTableFound(OcrReaderError):
    code: ErrorCode = "no_table_found"


class MappingFailed(OcrReaderError):
    code: ErrorCode = "mapping_failed"


class JobTimeout(OcrReaderError):
    code: ErrorCode = "timeout"


class JobCancelled(OcrReaderError):
    code: ErrorCode = "cancelled"


class InvalidRequest(OcrReaderError):
    code: ErrorCode = "invalid_request"


class StorageFailed(OcrReaderError):
    code: ErrorCode = "storage_error"


class ConfigurationError(OcrReaderError):
    code: ErrorCode = "configuration"


def classify(exc: BaseException) -> OcrReaderError:
    if isinstance(exc, OcrReaderError):
        return exc
    if isinstance(exc, TimeoutError):
        return JobTimeout(f"{type(exc).__name__}: {exc}")
    return InternalError(f"{type(exc).__name__}: {exc}")
