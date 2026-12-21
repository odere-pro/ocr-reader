from __future__ import annotations

import ast
from collections import Counter
from pathlib import Path

import pytest

from domain.kernel.errors import ERROR_SPECS, FAULT_GROUPS, Code, code_of

SRC = Path(__file__).resolve().parents[4]
ERRORS_FEATURE = SRC / "domain" / "kernel" / "errors"
OPS_CODES = frozenset((SRC / "ops").glob("*/codes.py"))
LITERAL_SKIPS: frozenset[str] = frozenset()

OLD_ADVICE = {
    "empty_file": (False, None),
    "file_too_large": (False, None),
    "unsupported_file": (False, None),
    "encrypted_file": (False, None),
    "no_table_found": (False, None),
    "mapping_failed": (False, None),
    "ocr_failed": (False, None),
    "model_unavailable": (True, 5),
    "untrusted_server": (False, None),
    "model_error": (True, None),
    "timeout": (True, None),
    "cancelled": (False, None),
    "invalid_request": (False, None),
    "storage_error": (True, None),
    "configuration": (False, None),
    "protocol_mismatch": (False, None),
    "model_route_refused": (False, None),
    "model_key_missing": (False, None),
    "model_not_evaluated": (False, None),
    "internal": (False, None),
}


@pytest.mark.req("REQ-13")
def test_the_codes_keep_their_strings():
    assert {code.value for code in Code} == set(OLD_ADVICE)


@pytest.mark.req("REQ-13")
def test_each_code_is_in_exactly_one_fault_group():
    counts = Counter(code for group in FAULT_GROUPS.values() for code in group)
    assert set(counts) == set(Code)
    assert [code for code, count in counts.items() if count > 1] == []


@pytest.mark.req("REQ-13")
def test_each_code_keeps_its_hint_and_retry_advice():
    assert set(ERROR_SPECS) == set(Code)
    assert {code.value: (s.retryable, s.retry_after_s) for code, s in ERROR_SPECS.items()} == OLD_ADVICE
    assert all(spec.hint for spec in ERROR_SPECS.values())


@pytest.mark.req("REQ-13")
@pytest.mark.parametrize(("given", "code"), [("timeout", Code.TIMEOUT), (None, Code.INTERNAL), ("gone", Code.INTERNAL)])
def test_an_unknown_code_counts_as_internal(given, code):
    assert code_of(given) is code


def _code_literals(path: Path) -> list[str]:
    values = {code.value for code in Code} - LITERAL_SKIPS
    found = ast.walk(ast.parse(path.read_text(encoding="utf-8")))
    return [f"{path}:{n.lineno}" for n in found if isinstance(n, ast.Constant) and n.value in values]


def _checked_modules() -> list[Path]:
    return [
        p
        for p in sorted(SRC.rglob("*.py"))
        if "tests" not in p.relative_to(SRC).parts and not p.is_relative_to(ERRORS_FEATURE) and p not in OPS_CODES
    ]


@pytest.mark.req("REQ-13")
def test_no_code_string_sits_outside_the_errors_feature():
    assert [hit for path in _checked_modules() for hit in _code_literals(path)] == []
