from __future__ import annotations

import pytest

from adapters.cli.exits import EXIT_CODES, exit_code_for
from domain.kernel.errors import Code

OLD_EXIT_CODES = {
    "empty_file": 3,
    "file_too_large": 3,
    "unsupported_file": 3,
    "encrypted_file": 3,
    "no_table_found": 4,
    "mapping_failed": 4,
    "ocr_failed": 4,
    "model_unavailable": 5,
    "untrusted_server": 5,
    "model_error": 5,
    "timeout": 124,
    "cancelled": 130,
    "invalid_request": 64,
    "storage_error": 1,
    "configuration": 78,
    "protocol_mismatch": 78,
    "model_route_refused": 78,
    "model_key_missing": 78,
    "model_not_evaluated": 78,
    "internal": 1,
}


@pytest.mark.req("REQ-16")
def test_each_code_has_one_exit_code_row():
    assert set(EXIT_CODES) == set(Code)


@pytest.mark.req("REQ-16")
def test_the_exit_codes_keep_their_values():
    assert {code.value: exit_code for code, exit_code in EXIT_CODES.items()} == OLD_EXIT_CODES


@pytest.mark.req("REQ-16")
@pytest.mark.parametrize(("given", "exit_code"), [("empty_file", 3), (None, 1), ("gone", 1)])
def test_an_unknown_code_exits_as_internal(given, exit_code):
    assert exit_code_for(given) == exit_code
