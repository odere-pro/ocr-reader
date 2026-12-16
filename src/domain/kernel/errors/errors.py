from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType

from domain.kernel.errors.codes import Code, code_of


@dataclass(frozen=True)
class ErrorSpec:
    hint: str
    retryable: bool = False
    retry_after_s: int | None = None


ERROR_SPECS: Mapping[Code, ErrorSpec] = MappingProxyType(
    {
        Code.EMPTY_FILE: ErrorSpec("The file is empty: send the statement file itself."),
        Code.FILE_TOO_LARGE: ErrorSpec("The file is over the size limit: split it or send fewer pages."),
        Code.UNSUPPORTED_FILE: ErrorSpec(
            "Unsupported file type: send PDF, PNG/JPEG, XLSX/XLS/ODS, CSV, TXT, CAMT.053, OFX or MT940."
        ),
        Code.ENCRYPTED_FILE: ErrorSpec(
            "The PDF is password-protected: remove the password (print to a new PDF) and send it again."
        ),
        Code.NO_TABLE_FOUND: ErrorSpec(
            "No transaction table was found: check it is a bank statement, or pass the pages that hold it."
        ),
        Code.MAPPING_FAILED: ErrorSpec(
            "The columns could not be mapped: enable use_agents, or add a recipe for this layout."
        ),
        Code.OCR_FAILED: ErrorSpec("The pages could not be read: send a sharper scan (300 dpi) or a digital PDF."),
        Code.MODEL_UNAVAILABLE: ErrorSpec(
            "The local model server is not reachable: start it and retry.", retryable=True, retry_after_s=5
        ),
        Code.UNTRUSTED_SERVER: ErrorSpec(
            "The model port is served by an unknown process: run a local model server on it."
        ),
        Code.MODEL_ERROR: ErrorSpec(
            "The model answered with something unusable: retry, or try another model.", retryable=True
        ),
        Code.TIMEOUT: ErrorSpec("The job hit its time limit: raise timeout_s or send fewer pages.", retryable=True),
        Code.CANCELLED: ErrorSpec("The caller cancelled the job: send it again to rerun."),
        Code.INVALID_REQUEST: ErrorSpec("The request is invalid: check the arguments against the schema."),
        Code.STORAGE_ERROR: ErrorSpec("Results could not be stored: check disk space and permissions.", retryable=True),
        Code.CONFIGURATION: ErrorSpec("The service is misconfigured: check the config file and adapters."),
        Code.PROTOCOL_MISMATCH: ErrorSpec(
            "The two processes speak other frame versions: run the same release of both."
        ),
        Code.MODEL_ROUTE_REFUSED: ErrorSpec(
            "The model route is closed for this run: use the local route, or the eval profile with a listed file."
        ),
        Code.MODEL_KEY_MISSING: ErrorSpec("The model route needs a key that is not set: set its key variable."),
        Code.MODEL_NOT_EVALUATED: ErrorSpec(
            "The installed model build has no eval record: install the evaluated build, or run the eval and record "
            "its digest."
        ),
        Code.INTERNAL: ErrorSpec("Unexpected error: report it with the run_id."),
    }
)


def spec_for(code: str | None) -> ErrorSpec:
    return ERROR_SPECS[code_of(code)]


class OcrReaderError(Exception):
    code: Code = Code.INTERNAL

    def __init__(self, message: str, *, code: Code | None = None) -> None:
        super().__init__(message)
        if code:
            self.code = code

    @property
    def spec(self) -> ErrorSpec:
        return spec_for(self.code)

    def to_dict(self) -> dict[str, object]:
        return {"code": self.code, "message": str(self), "hint": self.spec.hint, "retryable": self.spec.retryable}


class InternalError(OcrReaderError):
    code: Code = Code.INTERNAL


class UnsupportedFile(OcrReaderError):
    code: Code = Code.UNSUPPORTED_FILE


class FileTooLarge(OcrReaderError):
    code: Code = Code.FILE_TOO_LARGE


class EmptyFile(OcrReaderError):
    code: Code = Code.EMPTY_FILE


class EncryptedFile(OcrReaderError):
    code: Code = Code.ENCRYPTED_FILE


class ModelUnavailable(OcrReaderError):
    code: Code = Code.MODEL_UNAVAILABLE


class UntrustedServer(OcrReaderError):
    code: Code = Code.UNTRUSTED_SERVER


class ModelCallFailed(OcrReaderError):
    code: Code = Code.MODEL_ERROR


class NoTableFound(OcrReaderError):
    code: Code = Code.NO_TABLE_FOUND


class MappingFailed(OcrReaderError):
    code: Code = Code.MAPPING_FAILED


class JobTimeout(OcrReaderError):
    code: Code = Code.TIMEOUT


class JobCancelled(OcrReaderError):
    code: Code = Code.CANCELLED


class InvalidRequest(OcrReaderError):
    code: Code = Code.INVALID_REQUEST


class StorageFailed(OcrReaderError):
    code: Code = Code.STORAGE_ERROR


class ConfigurationError(OcrReaderError):
    code: Code = Code.CONFIGURATION


class ModelNotEvaluated(OcrReaderError):
    code: Code = Code.MODEL_NOT_EVALUATED


def classify(exc: BaseException) -> OcrReaderError:
    if isinstance(exc, OcrReaderError):
        return exc
    if isinstance(exc, TimeoutError):
        return JobTimeout(f"{type(exc).__name__}: {exc}")
    return InternalError(f"{type(exc).__name__}: {exc}")
