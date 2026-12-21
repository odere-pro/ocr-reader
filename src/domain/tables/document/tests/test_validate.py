import pytest

from domain.tables.document.markdown_tables import find_tables
from domain.tables.document.table_checks import text_numbers, validate_page
from tests.fakes import EXPECTED_MD

TEXT = """Consolidated income statement
EUR thousands
Revenue 12,345 11,020
Cost of sales (7,890) (6,950)
Gross profit 4,455 4,070
Operating expenses (2,100) (1,980)
Operating profit 2,355 2,090
"""


@pytest.mark.req("REQ-16")
def test_text_numbers_keeps_columns_apart():
    nums = text_numbers("Year 2024 2023 total 1 234 567")
    assert {"2024", "2023", "1234567"} <= nums


@pytest.mark.req("REQ-16")
def test_clean_page_has_no_warnings():
    tables = find_tables(EXPECTED_MD.replace("| Item | 2024 | 2023 |", "| Item | 2024 | 2023 |"))
    assert validate_page(tables, TEXT + "2024 2023") == []


@pytest.mark.req("REQ-16")
def test_wrong_number_is_flagged():
    bad = EXPECTED_MD.replace("12,345", "12,346")
    warnings = validate_page(find_tables(bad), TEXT + "2024 2023")
    assert len(warnings) == 1
    assert "12,346" in warnings[0]


@pytest.mark.req("REQ-16")
def test_scanned_page_only_checks_shape():
    md = "| a | b |\n|---|---|\n| 1 |\n"
    warnings = validate_page(find_tables(md), None)
    assert len(warnings) == 1
    assert "cell count" in warnings[0]
