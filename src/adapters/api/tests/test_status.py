from __future__ import annotations

import pytest

from adapters.api.status import HTTP_STATUS, http_status_for
from domain.kernel.errors import Code

OLD_HTTP_STATUS = {
    "empty_file": 400,
    "file_too_large": 413,
    "unsupported_file": 415,
    "encrypted_file": 422,
    "no_table_found": 422,
    "mapping_failed": 422,
    "ocr_failed": 422,
    "model_unavailable": 503,
    "untrusted_server": 503,
    "model_error": 502,
    "timeout": 504,
    "cancelled": 499,
    "invalid_request": 400,
    "storage_error": 500,
    "configuration": 500,
    "protocol_mismatch": 500,
    "model_route_refused": 500,
    "model_key_missing": 500,
    "model_not_evaluated": 500,
    "internal": 500,
}


@pytest.mark.req("REQ-17")
def test_each_code_has_one_http_status_row():
    assert set(HTTP_STATUS) == set(Code)


@pytest.mark.req("REQ-17")
def test_the_http_statuses_keep_their_values():
    assert {code.value: status for code, status in HTTP_STATUS.items()} == OLD_HTTP_STATUS


@pytest.mark.req("REQ-17")
@pytest.mark.parametrize(("given", "status"), [("file_too_large", 413), (None, 500), ("gone", 500)])
def test_an_unknown_code_answers_as_internal(given, status):
    assert http_status_for(given) == status
