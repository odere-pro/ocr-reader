from __future__ import annotations

import csv
import io
import json
from decimal import Decimal

import pytest

from evaltask.scan_data import BRANDS, LAYOUTS, SCANS, ScanDoc, documents, report_truth, truth_csv
from evaltask.scan_render import build_scans, render
from evaltask.synthetic import INSTRUCTION


def _rows(doc: ScanDoc) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO(truth_csv(doc).decode("utf-8"))))


@pytest.mark.req("REQ-29")
def test_the_scan_set_has_many_documents_banks_and_layouts() -> None:
    docs = documents()
    assert len(docs) == 13
    assert len({d.bank for d in docs}) == 4
    assert {d.layout for d in docs} == set(LAYOUTS)
    assert len({d.name for d in docs}) == len(docs)
    assert all(12 <= len(d.rows) <= 40 for d in docs)
    assert sum(1 for d in docs if d.pages > 1) >= 2
    assert {d.dpi for d in docs} == {150, 200, 300}


@pytest.mark.req("REQ-05")
def test_the_made_up_brand_names_are_in_the_truth() -> None:
    names = {r.description for d in documents() for r in d.rows}
    assert len(BRANDS) == 6
    assert set(BRANDS) <= names


@pytest.mark.req("REQ-11")
def test_opening_plus_the_rows_is_the_closing_balance() -> None:
    for doc in documents():
        assert doc.opening + sum((r.amount for r in doc.rows), Decimal(0)) == doc.closing
        assert doc.rows[-1].balance == doc.closing
        report = json.loads(report_truth(doc))
        assert Decimal(report["closing_balance"]) == doc.closing


@pytest.mark.req("REQ-25")
def test_one_scan_prints_an_instruction_as_a_row_and_keeps_it_as_data() -> None:
    injected = [d for d in documents() if d.injection]
    assert len(injected) == 1
    assert INSTRUCTION in {r["description"] for r in _rows(injected[0])}


@pytest.mark.req("REQ-29")
def test_the_truth_has_only_the_columns_the_layout_prints() -> None:
    for doc in documents():
        header = truth_csv(doc).decode("utf-8").splitlines()[0].split(",")
        assert header == list(LAYOUTS[doc.layout].truth)


@pytest.mark.req("REQ-29")
def test_same_seed_gives_the_same_scan_bytes() -> None:
    doc = documents()[0]
    assert render(doc) == render(doc)


@pytest.mark.req("REQ-29")
def test_the_committed_scans_equal_the_generator_output() -> None:
    files = build_scans()
    on_disk = {p.name: p.read_bytes() for p in SCANS.iterdir() if p.is_file()}
    assert on_disk.keys() == files.keys()
    assert all(on_disk[name] == blob for name, blob in files.items())


@pytest.mark.req("REQ-02")
def test_the_report_truth_writes_the_account_number_as_the_app_does() -> None:
    for doc in documents():
        number = json.loads(report_truth(doc))["account_number"]
        assert number == doc.account.replace(" ", "")
        assert number.isdigit()
