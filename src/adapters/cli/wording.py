from __future__ import annotations

from domain.kernel.errors import Code

STAGE_TEXT: dict[str, str] = {
    "read": "opening the file",
    "extract": "reading the pages",
    "transform": "checking the rows",
    "done": "done",
}

STATUS_TEXT: dict[str, str] = {
    "ok": "verified",
    "needs_review": "needs review",
    "failed": "failed",
}

METHOD_TEXT: dict[str, str] = {
    "recipe": "saved recipe",
    "alias": "known columns",
    "model": "model draft",
    "none": "built-in reader",
}

GATE_TEXT: dict[str, str] = {
    "rows_found": "no transactions were found",
    "no_parse_errors": "some cells could not be read as a date or an amount",
    "balance_chain": "a balance does not follow from the row before it",
    "opening_plus_sum_is_closing": "opening balance plus the rows does not give the closing balance",
    "printed_balances": "a balance printed on the statement does not match the rows",
    "rows_left_out": "some amounts or tables were left out",
    "signs_verified": "the money direction (in or out) of some rows is not proven",
    "skip_patterns": "a drafted recipe dropped a pattern that must be skipped",
    "dates": "some dates are outside the statement period",
    "row_count": "the row count differs from the text layer of the PDF",
    "all_pages_read": "not every page could be read",
    "page_checks": "a page has a reading problem",
    "model_rows_verified": "no balance confirms some amounts that the model read",
    "model_text_verified": "the model read these rows from an image; check names and descriptions",
    "multi_account": "the file holds several accounts that cannot be told apart",
    "statements_distinct": "two statements repeat or do not continue each other",
    "input_quality": "the image quality is low",
    "low_quality_input": "the image quality is low",
    "ocr_cross_read": "two readings of a page disagree",
}

ERROR_TEXT: dict[str, str] = {
    Code.UNSUPPORTED_FILE: "this file type is not supported",
    Code.FILE_TOO_LARGE: "the file is too large",
    Code.EMPTY_FILE: "the file is empty",
    Code.ENCRYPTED_FILE: "the PDF has a password",
    Code.MODEL_UNAVAILABLE: "the local model server does not answer; start Ollama and run make app doctor",
    Code.UNTRUSTED_SERVER: "the model server is not on this computer",
    Code.MODEL_ERROR: "the model gave an answer that could not be used",
    Code.OCR_FAILED: "the pages could not be read",
    Code.NO_TABLE_FOUND: "no transaction table was found",
    Code.MAPPING_FAILED: "the columns could not be mapped",
    Code.TIMEOUT: "the file took longer than the time limit",
    Code.CANCELLED: "the run was cancelled",
    Code.INVALID_REQUEST: "the request is not valid",
    Code.STORAGE_ERROR: "the outputs could not be written",
    Code.CONFIGURATION: "the configuration is not valid",
    Code.PROTOCOL_MISMATCH: "the sidecar runs another protocol version",
    Code.MODEL_ROUTE_REFUSED: "this file may not go to that model route",
    Code.MODEL_KEY_MISSING: "the key for the model route is missing",
    Code.MODEL_NOT_EVALUATED: "the installed model build has no eval record; run make app doctor",
    Code.INTERNAL: "an internal error stopped the run",
}


def stage_text(stage: str) -> str:
    return STAGE_TEXT.get(stage, stage)


def status_text(status: str) -> str:
    return STATUS_TEXT.get(status, status)


def method_text(method: str) -> str:
    return METHOD_TEXT.get(method, method)


def reason_text(reason: str) -> str:
    name, _, detail = reason.partition(": ")
    sentence = GATE_TEXT.get(name)
    if sentence is None:
        return reason
    return f"{sentence} [{name}]" + (f" ({detail})" if detail else "")


def error_text(code: str | None) -> str:
    return ERROR_TEXT.get(code, code or "unknown error") if code else "unknown error"
