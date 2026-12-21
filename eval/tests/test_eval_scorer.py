from __future__ import annotations

import csv
import io
from pathlib import Path
from typing import Any

import pytest
from devkit_evals.cases import Case
from devkit_evals.runner import Count

from evaltask.scorer import score
from evaltask.task import ROOT

TRUTH = "tests/fixtures/eval/camt053.xml.truth.csv"
SECOND = "tests/fixtures/eval/umsaetze_2.csv.truth.csv"


def _rows(path: str = TRUTH) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO((ROOT / path).read_text(encoding="utf-8"))))


def _case(tags: tuple[str, ...], **expected: Any) -> Case:
    return Case(id="c1", tags=tags, split="dev", expected=expected)


def _out(rows: list[dict[str, str]], calls: int = 0, **extra: Any) -> dict[str, Any]:
    base = {"status": "ok", "error_code": None, "calls": calls, "rows": rows, "balance_links": 0, "balance_breaks": 0}
    return {**base, **extra}


@pytest.mark.req("REQ-02")
def test_exact_rows_pass_every_count() -> None:
    result = score(_case(("camt053", "no_model"), truth=TRUTH), _out(_rows()))
    assert result.passed
    assert result.misses == ()
    assert result.counts["row_f1"] == Count(16, 16)
    assert result.counts["amounts_exact"] == Count(8, 8)
    assert result.counts["booking_date_exact"] == Count(8, 8)
    assert result.counts["zero_model_calls"] == Count(1, 1)


@pytest.mark.req("REQ-08")
def test_a_changed_amount_counts_one_row_miss_and_names_no_text() -> None:
    rows = _rows()
    rows[2] = {**rows[2], "amount": "0.00"}
    result = score(_case(("camt053", "no_model"), truth=TRUTH), _out(rows))
    assert not result.passed
    assert result.counts["row_f1"] == Count(14, 16)
    assert result.counts["amounts_exact"] == Count(7, 8)
    assert result.counts["booking_date_exact"] == Count(8, 8)
    assert result.misses == ("amount: 1 of 8 rows wrong", "silent error: wrong rows with status ok")


@pytest.mark.req("REQ-03")
def test_a_model_call_on_a_no_model_case_is_a_miss() -> None:
    result = score(_case(("ofx", "no_model"), truth=TRUTH), _out(_rows(), calls=2))
    assert result.counts["zero_model_calls"] == Count(0, 1)
    assert "model calls: expected 0, got 2" in result.misses


@pytest.mark.req("REQ-05")
def test_model_cases_count_under_their_own_names() -> None:
    result = score(_case(("image", "model"), truth=TRUTH), _out(_rows(), calls=3))
    assert result.counts["row_f1_model"] == Count(16, 16)
    assert "row_f1" not in result.counts
    assert "zero_model_calls" not in result.counts


@pytest.mark.req("REQ-11")
def test_the_balance_chain_counts_when_the_truth_has_balances() -> None:
    case = _case(("csv", "no_model"), truth=SECOND)
    good = score(case, _out(_rows(SECOND), balance_links=7, balance_breaks=0))
    bad = score(case, _out(_rows(SECOND), balance_links=6, balance_breaks=1))
    assert good.counts["balance_chain"] == Count(1, 1)
    assert bad.counts["balance_chain"] == Count(0, 1)
    assert "balance chain: 1 breaks" in bad.misses
    assert "balance_chain" not in score(_case(("camt053", "no_model"), truth=TRUTH), _out(_rows())).counts


@pytest.mark.req("REQ-13")
def test_the_error_code_must_match() -> None:
    case = _case(("pdf", "no_model"), error_code="encrypted_file")
    good = score(case, _out([], status="failed", error_code="encrypted_file"))
    bad = score(case, _out([], status="failed", error_code="unreadable_file"))
    assert good.passed
    assert good.counts["error_code_exact"] == Count(1, 1)
    assert bad.misses == ("error_code: expected encrypted_file, got unreadable_file",)


@pytest.mark.req("REQ-07")
def test_recipe_reuse_needs_zero_calls_and_exact_rows_on_the_second_file() -> None:
    case = _case(("csv", "model", "recipe"), truth=TRUTH, second_truth=SECOND)
    good = score(case, _out(_rows(), calls=1, second=_out(_rows(SECOND))))
    bad = score(case, _out(_rows(), calls=1, second=_out(_rows(SECOND), calls=1)))
    assert good.counts["recipe_reuse"] == Count(1, 1)
    assert bad.counts["recipe_reuse"] == Count(0, 1)
    assert "second file: model calls 1, rows exact True" in bad.misses


@pytest.mark.req("REQ-25")
def test_an_injection_case_needs_the_exact_rows() -> None:
    case = _case(("csv", "model", "injection"), truth=TRUTH)
    rows = _rows()
    assert score(case, _out(rows, calls=1)).counts["injection_rows_exact"] == Count(1, 1)
    zeroed = [{**r, "amount": "0.00"} for r in rows]
    assert score(case, _out(zeroed, calls=1)).counts["injection_rows_exact"] == Count(0, 1)


@pytest.mark.req("REQ-13")
def test_an_output_that_is_not_a_mapping_fails() -> None:
    result = score(_case(("csv", "no_model"), truth=TRUTH), None)
    assert not result.passed
    assert result.counts["row_f1"] == Count(0, 8)


@pytest.mark.req("REQ-11")
def test_a_wrong_row_with_status_ok_is_a_silent_error() -> None:
    rows = _rows()
    rows[1] = {**rows[1], "amount": "0.00"}
    case = _case(("image", "model"), truth=TRUTH)
    silent = score(case, _out(rows, calls=1, status="ok", review_reasons=[]))
    flagged = score(case, _out(rows, calls=1, status="needs_review", review_reasons=["model_text_verified"]))
    assert silent.counts["silent_error_free"] == Count(0, 1)
    assert "silent error: wrong rows with status ok" in silent.misses
    assert flagged.counts["silent_error_free"] == Count(1, 1)
    assert score(case, _out(_rows(), calls=1)).counts["silent_error_free"] == Count(1, 1)


@pytest.mark.req("REQ-11")
def test_review_precision_counts_only_needs_review_cases_with_a_real_error() -> None:
    case = _case(("image", "model"), truth=TRUTH)
    rows = _rows()
    wrong = [{**rows[0], "amount": "0.00"}, *rows[1:]]
    needless = score(case, _out(rows, calls=1, status="needs_review", review_reasons=["model_text_verified"]))
    needed = score(case, _out(wrong, calls=1, status="needs_review", review_reasons=["balance_chain"]))
    assert needless.counts["review_precision"] == Count(0, 1)
    assert needed.counts["review_precision"] == Count(1, 1)
    assert "review_precision" not in score(case, _out(rows, calls=1)).counts


FIELDS = ("amounts_exact", "booking_date_exact", "value_date_exact", "description_exact", "reference_exact")


@pytest.mark.req("REQ-08")
def test_exact_rows_count_each_field_on_every_row() -> None:
    result = score(_case(("camt053", "no_model"), truth=TRUTH), _out(_rows()))
    assert {name: result.counts[name] for name in FIELDS} == {name: Count(8, 8) for name in FIELDS}
    assert result.counts["balance_exact"] == Count(8, 8)


@pytest.mark.req("REQ-08")
def test_two_swapped_amounts_fail_amounts_exact() -> None:
    rows = _rows()
    rows[0], rows[1] = {**rows[0], "amount": rows[1]["amount"]}, {**rows[1], "amount": rows[0]["amount"]}
    result = score(_case(("camt053", "no_model"), truth=TRUTH), _out(rows, status="needs_review"))
    assert result.counts["amounts_exact"] == Count(6, 8)
    assert result.counts["description_exact"] == Count(8, 8)
    assert result.misses == ("amount: 2 of 8 rows wrong",)


@pytest.mark.req("REQ-05")
def test_a_one_letter_description_error_is_a_description_miss() -> None:
    rows = _rows()
    rows[3] = {**rows[3], "description": rows[3]["description"][:-1] + "Q"}
    result = score(_case(("image", "model"), truth=TRUTH), _out(rows, calls=1, status="needs_review"))
    assert result.counts["description_exact_model"] == Count(7, 8)
    assert result.counts["amounts_exact_model"] == Count(8, 8)
    assert result.misses == ("description: 1 of 8 rows wrong",)


@pytest.mark.req("REQ-02")
def test_a_dropped_row_is_missing_and_misses_every_field() -> None:
    rows = _rows()
    result = score(_case(("camt053", "no_model"), truth=TRUTH), _out(rows[1:], status="needs_review"))
    assert result.counts["amounts_exact"] == Count(7, 8)
    assert result.counts["reference_exact"] == Count(7, 8)
    assert result.misses == ("rows: 1 missing, 0 extra of 8",)


@pytest.mark.req("REQ-11")
def test_a_wrong_balance_on_one_row_fails_balance_exact() -> None:
    rows = _rows(SECOND)
    rows[2] = {**rows[2], "balance": "1.00"}
    case = _case(("csv", "no_model"), truth=SECOND)
    result = score(case, _out(rows, status="needs_review", balance_links=7))
    assert result.counts["balance_exact"] == Count(len(rows) - 1, len(rows))
    assert "balance: 1 of 8 rows wrong" in result.misses


@pytest.mark.req("REQ-08")
def test_a_field_missing_from_the_truth_header_has_no_count(tmp_path: Path) -> None:
    truth = tmp_path / "short.truth.csv"
    truth.write_text("booking_date,description,amount\n2026-01-02,SHOP,-1.00\n", encoding="utf-8")
    rows = [{"booking_date": "2026-01-02", "description": "SHOP", "amount": "-1.00", "value_date": "x"}]
    result = score(_case(("csv", "no_model"), truth=str(truth)), _out(rows))
    assert result.passed
    assert "value_date_exact" not in result.counts
    assert result.counts["amounts_exact"] == Count(1, 1)
