# pii-scan: synthetic
"""CAMT.053 / OFX / MT940 files go through the real pipeline to a report; no model is ever called."""

from __future__ import annotations

from typing import Any

import pytest

from application.ports import PageImage
from domain.report import ProcessMetadata

from .test_camt053 import build_camt053
from .test_mt940 import MT940
from .test_ofx import build_sgml
from .test_use_case import req, service


class ForbiddenModel:
    """Stands in for both the OCR and the LLM port; any call is a test failure."""

    def transcribe(self, page: PageImage, **_: Any) -> Any:
        raise AssertionError("model must not be called for a structured bank file")

    def complete_json(self, **_: Any) -> Any:
        raise AssertionError("model must not be called for a structured bank file")


def _parse(name: str, data: bytes):
    svc, _, _ = service(ForbiddenModel(), ForbiddenModel())
    result = svc.parse(req(name, data))
    assert result.metadata.models.calls == 0
    assert result.metadata.models.used == []
    return result


@pytest.mark.req("REQ-03")
@pytest.mark.parametrize(
    ("name", "data", "kind", "amounts"),
    [
        ("stmt.xml", build_camt053(), "camt053", ["1500.00", "-249.50", "249.50"]),
        ("export.ofx", build_sgml(), "ofx", ["-21304.16", "150000.00", "-109.00"]),
        pytest.param(
            "swift.sta",
            MT940.encode(),
            "mt940",
            ["-250.50", "2000.00", "100.00", "-49.50"],
        ),
    ],
)
def test_bank_file_reaches_report(name: str, data: bytes, kind: str, amounts: list[str]) -> None:
    result = _parse(name, data)
    assert result.ok, result.metadata.error_code
    assert result.metadata.input.file_type == kind
    assert [f"{t.amount:.2f}" for t in result.report.transactions] == amounts
    again = ProcessMetadata.model_validate_json(result.metadata.model_dump_json())
    assert again.input.file_type == kind


def _closing_gate(result):
    return next(g for g in result.metadata.quality.gates if g.name == "opening_plus_sum_is_closing")


@pytest.mark.req("REQ-11")
def test_mt940_wrong_closing_balance_fails_gate_and_reports_stated_closing() -> None:
    bad = MT940.replace(":62F:C240105SEK2800,00", ":62F:C240105SEK9999,00")
    result = _parse("swift.sta", bad.encode())
    assert result.report.closing_balance == 9999.00
    assert result.report.opening_balance == 1000.00
    assert not _closing_gate(result).passed
    assert result.metadata.status == "needs_review"


@pytest.mark.req("REQ-11")
def test_mt940_stated_closing_balance_passes_gate() -> None:
    result = _parse("swift.sta", MT940.encode())
    assert result.report.closing_balance == 2800.00
    assert result.report.opening_balance == 1000.00
    assert _closing_gate(result).passed


@pytest.mark.req("REQ-03")
@pytest.mark.parametrize(
    ("name", "data", "kind"),
    [
        ("stmt.xml", build_camt053(), "camt053"),
        ("export.ofx", build_sgml(), "ofx"),
        ("swift.sta", MT940.encode(), "mt940"),
    ],
)
def test_bank_file_recipe_kind_is_the_file_type(name: str, data: bytes, kind: str) -> None:
    """MT940 pages are method="text"; the recipe kind must still be the file type, never "pdf"."""
    meta = _parse(name, data).metadata
    assert meta.recipe.id is not None
    assert f"-{kind}-" in meta.recipe.id
    assert "-pdf-" not in meta.recipe.id


@pytest.mark.req("REQ-03")
@pytest.mark.parametrize("name", ["swift.sta"])
def test_mt940_unknown_iban_never_calls_model(name: str) -> None:
    data = MT940.replace("SE3550000000054910000003", "DE89370400440532013000").encode()
    result = _parse(name, data)
    assert result.ok, result.metadata.error_code
    assert result.metadata.bank.method == "none"
