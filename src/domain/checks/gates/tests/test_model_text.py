from __future__ import annotations

import pytest

from domain.checks.gates import MODEL_TEXT, READING_GATES, model_text_gate
from domain.tables.document import DocPage
from tests.test_use_case import GOOD_MD, FakeOCR, req, scan_pdf, service, statement_pdf

pytestmark = pytest.mark.req("REQ-11")


def _pages(*methods: str) -> list[DocPage]:
    return [DocPage(number=i, method=m) for i, m in enumerate(methods, start=1)]  # type: ignore[arg-type]


def test_a_scan_with_a_valid_balance_chain_still_needs_review_for_its_text() -> None:
    svc, _, _ = service(FakeOCR([GOOD_MD]))
    r = svc.parse(req("scan.pdf", scan_pdf()))
    gate = next(g for g in r.metadata.quality.gates if g.name == MODEL_TEXT)

    assert (gate.passed, gate.applicable) == (False, True)
    assert "page(s) 1" in gate.detail
    assert r.metadata.status == "needs_review"
    assert any(x.startswith(f"{MODEL_TEXT}:") for x in r.metadata.quality.review_reasons)
    assert len(r.report.transactions) == 3


def test_a_pdf_with_a_text_layer_read_by_the_model_stays_ok() -> None:
    svc, _, _ = service(FakeOCR([GOOD_MD]))
    r = svc.parse(req("s.pdf", statement_pdf(header=("Dag", "Dag 2", "Vad", "Kronor", "Kvar"))))

    assert r.metadata.status == "ok"
    assert next(g for g in r.metadata.quality.gates if g.name == MODEL_TEXT).applicable is False


def test_only_rows_on_image_only_pages_count() -> None:
    assert model_text_gate({1, 2}, _pages("text", "ocr+text_layer")).applicable is False
    assert model_text_gate({1}, _pages("text", "ocr")).applicable is False
    gate = model_text_gate({1, 2}, _pages("text", "ocr"))
    assert (gate.passed, gate.applicable) == (False, True)
    assert "page(s) 2" in gate.detail


def test_the_text_gate_does_not_blame_the_layout_recipe() -> None:
    assert MODEL_TEXT in READING_GATES
