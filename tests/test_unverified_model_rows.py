"""Rows the model read (``ocr``, ``ocr+text_layer`` pages) need a math check that verifies their amounts: a
passing balance chain or a passing opening + sum = closing. Without one they are ``needs_review`` with a reason, never a
silent ``ok`` (ADR 0001). Sheet, text-layer and bank-file rows are unchanged."""

from __future__ import annotations

import pytest

from domain.document import DocPage
from domain.gates import MODEL_ROWS, READING_GATES, model_rows_gate
from domain.normalise import Normalised
from domain.report import BalanceCheck

from .corpus_files import corpus_file
from .test_low_resolution import NO_BALANCE_MD
from .test_use_case import GOOD_MD, FakeOCR, hb_csv, req, scan_pdf, service

_HEAD = "| Reskontradatum | Transaktionsdatum | Text | Belopp |\n|---|---|---|---:|\n"
OPEN_CLOSE_MD = (
    _HEAD
    + "|  |  | Ingående saldo | 116 000,00 |\n"
    + NO_BALANCE_MD.split("|---:|\n", 1)[1]
    + "|  |  | Utgående saldo | 85 586,84 |\n"
)
WRONG_CLOSE_MD = OPEN_CLOSE_MD.replace("85 586,84", "85 695,84")


def _gate(r, name=MODEL_ROWS):  # type: ignore[no-untyped-def]
    return next(g for g in r.metadata.quality.gates if g.name == name)


@pytest.mark.req("REQ-11")
def test_model_rows_without_balances_or_opening_and_closing_need_review():
    svc, _, _ = service(FakeOCR([NO_BALANCE_MD]))
    r = svc.parse(req("scan.pdf", scan_pdf()))
    assert _gate(r, "balance_chain").applicable is False
    assert _gate(r, "ocr_cross_read").passed  # both readings agree: only the math is missing
    gate = _gate(r)
    assert (gate.passed, gate.applicable) == (False, True)
    for part in ("3 row(s)", "page(s) 1", "no balance column", "opening and closing"):
        assert part in gate.detail
    assert r.metadata.status == "needs_review"
    assert r.metadata.quality.data_verified is False
    assert any(x.startswith(f"{MODEL_ROWS}:") for x in r.metadata.quality.review_reasons)
    assert len(r.report.transactions) == 3  # the rows are still returned, with the reason


@pytest.mark.req("REQ-11")
def test_model_rows_with_a_valid_balance_chain_are_ok():
    svc, _, _ = service(FakeOCR([GOOD_MD]))
    r = svc.parse(req("scan.pdf", scan_pdf()))
    gate = _gate(r)
    assert (gate.passed, gate.applicable) == (True, True)
    assert r.metadata.status == "ok"


@pytest.mark.req("REQ-11")
def test_model_rows_checked_by_printed_opening_and_closing_are_ok():
    svc, _, _ = service(FakeOCR([OPEN_CLOSE_MD]))
    r = svc.parse(req("scan.pdf", scan_pdf()))
    assert _gate(r, "opening_plus_sum_is_closing").passed
    assert _gate(r, "opening_plus_sum_is_closing").applicable
    assert (_gate(r).passed, _gate(r).applicable) == (True, True)
    assert r.metadata.status == "ok"


@pytest.mark.req("REQ-11")
def test_model_rows_whose_opening_and_closing_disagree_need_review():
    svc, _, _ = service(FakeOCR([WRONG_CLOSE_MD]))
    r = svc.parse(req("scan.pdf", scan_pdf()))
    assert not _gate(r, "opening_plus_sum_is_closing").passed
    assert not _gate(r).passed
    assert "failed" in _gate(r).detail
    assert r.metadata.status == "needs_review"


@pytest.mark.req("REQ-11")
def test_a_sharp_scan_without_balances_needs_review():
    svc, _, _ = service(FakeOCR([NO_BALANCE_MD]))
    r = svc.parse(req("s.pdf", corpus_file("scan_300dpi.pdf")[1]))  # sharp, high resolution: no input_quality hit
    assert _gate(r, "input_quality").applicable is False
    assert not _gate(r).passed
    assert r.metadata.status == "needs_review"


def _pages(*methods: str) -> list[DocPage]:
    return [DocPage(number=i, method=m) for i, m in enumerate(methods, start=1)]  # type: ignore[arg-type]


@pytest.mark.req("REQ-11")
def test_text_layer_rows_without_balances_are_unchanged():
    """A digital PDF's text layer is read by code, not by the model: no balance column still passes."""
    n = Normalised()
    gate = model_rows_gate(n, {1, 2}, _pages("text", "text"))
    assert (gate.passed, gate.applicable) == (True, False)


@pytest.mark.req("REQ-11")
def test_rows_read_with_the_text_layer_as_a_hint_are_still_model_rows():
    n = Normalised()
    gate = model_rows_gate(n, {1, 2}, _pages("text", "ocr+text_layer"))
    assert (gate.passed, gate.applicable) == (False, True)
    assert "page(s) 2" in gate.detail


@pytest.mark.req("REQ-11")
def test_a_model_page_without_rows_does_not_count():
    gate = model_rows_gate(Normalised(), {1}, _pages("text", "ocr"))
    assert gate.applicable is False


@pytest.mark.req("REQ-11")
def test_a_verified_chain_passes_and_a_broken_one_fails():
    ok = Normalised(balance_check=BalanceCheck(links=2, breaks=0, pass_rate=1.0))
    broken = Normalised(balance_check=BalanceCheck(links=2, breaks=1, pass_rate=0.5))
    assert model_rows_gate(ok, {1}, _pages("ocr")).passed
    gate = model_rows_gate(broken, {1}, _pages("ocr"))
    assert not gate.passed
    assert "failed" in gate.detail


@pytest.mark.req("REQ-11")
def test_sheet_rows_are_unchanged():
    name, data = hb_csv()
    svc, _, _ = service()
    r = svc.parse(req(name, data))
    gate = _gate(r)
    assert (gate.passed, gate.applicable) == (True, False)
    assert gate.detail == "no rows read by the model"
    assert r.metadata.status == "ok"


@pytest.mark.req("REQ-11")
def test_the_gate_is_a_reading_gate_so_no_recipe_redraft_chases_it():
    assert MODEL_ROWS in READING_GATES
