"""PDF pages are rasterised only when the model must read them, and dropped once the page is done."""

from __future__ import annotations

import pytest

from adapters.readers import FileReader
from adapters.readers.pdf import iter_pages

from .test_use_case import GOOD_MD, WRONG_MD, FakeOCR, req, scan_pdf, service, statement_pdf


class SpyReader(FileReader):
    def __init__(self, **kw) -> None:  # type: ignore[no-untyped-def]
        super().__init__(**kw)
        self.renders: list[tuple[int, int | None]] = []
        self.bands: list[int] = []
        self.images = []

    def read(self, data, filename, *, pages=None):  # type: ignore[no-untyped-def]
        result = super().read(data, filename, pages=pages)
        self.images = list(result.images)
        return result

    def render_bands(self, data, filename, page, **kw):  # type: ignore[no-untyped-def]
        self.bands.append(page)
        return super().render_bands(data, filename, page, **kw)

    def render_page(self, data, filename, page, *, dpi=None):  # type: ignore[no-untyped-def]
        self.renders.append((page, dpi))
        return super().render_page(data, filename, page, dpi=dpi)


def spy_service(ocr):  # type: ignore[no-untyped-def]
    svc, _, _ = service(ocr)
    reader = SpyReader(dpi=72)
    svc.reader = reader  # pyright: ignore[reportAttributeAccessIssue]  # swap in the spy
    return svc, reader


@pytest.mark.req("REQ-04")
def test_read_renders_no_pdf_page(digital_pdf, scanned_pdf):
    for pdf in (digital_pdf, scanned_pdf):
        read = FileReader(dpi=72).read(pdf.read_bytes(), "x.pdf")
        assert read.images
        assert all(img.image_png == b"" for img in read.images)


@pytest.mark.req("REQ-05")
def test_render_page_without_dpi_matches_the_eager_render(scanned_pdf):
    data = scanned_pdf.read_bytes()
    reader = FileReader(dpi=72, max_side=500)
    page = reader.render_page(data, "x.pdf", 1)
    [eager] = list(iter_pages(data, [1], dpi=72, max_side=500))
    assert page is not None
    assert page.image_png == eager.image_png


@pytest.mark.req("REQ-04")
def test_digital_pdf_with_good_tables_is_never_rasterised():
    ocr = FakeOCR([GOOD_MD])
    svc, reader = spy_service(ocr)
    r = svc.parse(req("s.pdf", statement_pdf()))
    assert r.ok
    assert ocr.calls == []
    assert reader.renders == []
    assert reader.images
    assert all(img.image_png == b"" for img in reader.images)


@pytest.mark.req("REQ-05")
def test_scanned_pdf_is_rendered_on_demand_and_dropped_after():
    ocr = FakeOCR([WRONG_MD, GOOD_MD])
    svc, reader = spy_service(ocr)
    r = svc.parse(req("scan.pdf", scan_pdf()))
    assert r.metadata.status == "ok"
    assert len(ocr.calls) == 3  # read, zoomed reading (1 band), balance repair
    assert all(c[2] > 0 for c in ocr.calls)
    assert reader.renders == [(1, None), (1, svc.settings.retry_dpi)]
    assert reader.bands == [1]
    assert all(img.image_png == b"" for img in reader.images)


@pytest.mark.req("REQ-05")
def test_text_page_reread_renders_only_the_flagged_page():
    ocr = FakeOCR([GOOD_MD])
    svc, reader = spy_service(ocr)
    r = svc.parse(req("s.pdf", statement_pdf(md=WRONG_MD)))
    assert len(ocr.calls) == 1
    assert ocr.calls[0][2] > 0
    assert r.report.transactions[2].amount == -109
    assert reader.renders == [(1, None)]
