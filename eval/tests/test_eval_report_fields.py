from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from devkit_evals.cases import Case
from devkit_evals.runner import Count

from domain.kernel.report import StatementReport
from evaltask.report_fields import csv_safe, report_fields
from evaltask.scorer import score
from evaltask.task import ROOT

REPORT = "tests/fixtures/eval/scans/scan_01_plain.pdf.report.json"


def _want() -> dict[str, str]:
    return json.loads((ROOT / REPORT).read_text(encoding="utf-8"))


def _out(report: dict[str, str], **extra: Any) -> dict[str, Any]:
    base = {"status": "ok", "error_code": None, "calls": 2, "rows": [], "balance_links": 0, "balance_breaks": 0}
    return {**base, "report": report, **extra}


def _case(**expected: Any) -> Case:
    return Case(id="c1", tags=("pdf", "model"), split="dev", expected=expected)


@pytest.mark.req("REQ-02")
def test_right_report_fields_count_six_of_six_and_add_no_miss() -> None:
    result = score(_case(report=REPORT), _out(_want()))
    assert result.counts["report_fields_exact_model"] == Count(6, 6)
    assert result.misses == ()


@pytest.mark.req("REQ-02")
def test_a_wrong_closing_balance_counts_five_of_six_and_keeps_the_verdict() -> None:
    result = score(_case(report=REPORT), _out({**_want(), "closing_balance": "0.00"}))
    assert result.counts["report_fields_exact_model"] == Count(5, 6)
    assert result.passed


@pytest.mark.req("REQ-02")
def test_no_report_output_counts_zero() -> None:
    result = score(_case(report=REPORT), _out({}))
    assert result.counts["report_fields_exact_model"] == Count(0, 6)


@pytest.mark.req("REQ-02")
def test_report_fields_read_the_values_as_text() -> None:
    report = StatementReport(currency="SEK", period_start=date(2026, 1, 1), opening_balance=Decimal("10.5"))
    fields = report_fields(report)
    assert (fields["currency"], fields["period_start"], fields["opening_balance"]) == ("SEK", "2026-01-01", "10.50")
    assert fields["account_number"] == ""


@pytest.mark.req("REQ-25")
@pytest.mark.parametrize(
    ("text", "safe"),
    [
        ("description\n'=SUMMA(A1:A9)\n", True),
        ("description\n=SUMMA(A1:A9)\n", False),
        ("description\n@IMPORT\n", False),
        ("description\nCIRKLE K\n", True),
        ("amount\n-400.28\n", True),
        ("", True),
    ],
)
def test_csv_safe_flags_a_text_cell_that_runs_as_a_formula(text: str, safe: bool) -> None:
    assert csv_safe(text) is safe


@pytest.mark.req("REQ-25")
def test_an_unsafe_csv_fails_the_case_with_a_named_miss() -> None:
    result = score(_case(csv_safe=True), _out({}, csv_safe=False))
    assert result.counts["csv_safe"] == Count(0, 1)
    assert "csv_safe: a text cell runs as a formula" in result.misses
    assert score(_case(csv_safe=True), _out({}, csv_safe=True)).counts["csv_safe"] == Count(1, 1)
