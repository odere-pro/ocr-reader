from __future__ import annotations

import pytest

from adapters.readers.registry import FileReader
from application.ports import DocumentSource
from application.ports.fakes import FakeDocumentSource

pytestmark = pytest.mark.req("REQ-28")

CONTRACTS = ("DocumentReader", "PageRenderer", "DocumentSource")
CSV = b"Datum;Belopp\n2026-10-01;-1,00\n"


@pytest.fixture(params=["fake", "real"])
def reader(request: pytest.FixtureRequest) -> DocumentSource:
    return FakeDocumentSource() if request.param == "fake" else FileReader(dpi=72)


def test_a_csv_reads_and_has_no_page_to_render(reader: DocumentSource) -> None:
    assert reader.read(CSV, "x.csv").file_type == "csv"
    assert reader.read(CSV, "x.csv", preview=True).file_type == "csv"
    assert reader.render_page(CSV, "x.csv", 1) is None
    assert reader.render_bands(CSV, "x.csv", 1) == []
