from __future__ import annotations

import pytest

from tests.test_use_case import FakeLLM, req, service

GAP_CSV = b"booking_date;amount\n2026-01-02;-12.50\n"
UNKNOWN_CSV = b"booking_date;Zqx;amount\n2026-01-02;HYRA;-12.50\n"


@pytest.mark.req("REQ-01")
@pytest.mark.req("REQ-07")
def test_known_header_without_description_fails_with_no_model_call():
    llm = FakeLLM([{}])
    svc, _, _ = service(llm=llm)
    r = svc.parse(req("statement.pdf", GAP_CSV))
    m = r.metadata
    assert m.status == "failed"
    assert m.error_code == "no_table_found"
    assert m.input.file_type == "csv"
    assert m.models.calls == 0
    assert llm.calls == []


@pytest.mark.req("REQ-07")
def test_unknown_column_still_lets_the_model_draft_a_recipe():
    llm = FakeLLM([{}])
    svc, _, _ = service(llm=llm)
    r = svc.parse(req("statement.csv", UNKNOWN_CSV))
    assert r.metadata.models.calls > 0
