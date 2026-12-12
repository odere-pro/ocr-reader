"""``ocr_cross_read``. A page the model reads from its image alone is read a second time in
zoomed bands (about twice the glyph size); rows are aligned on (booking date, amount, balance) and any disagreement on
dates, description, counterparty or reference (and on money when the balance chain does not verify it) fails the gate,
so a misread cell can never end as a plain ``ok``."""

from __future__ import annotations

import io
from dataclasses import dataclass

import pytest
from PIL import Image, ImageDraw

from adapters.readers import FileReader
from adapters.readers.images import band_boxes, pixel_budget, zoom_bands
from application.ports import OCRResult, PageImage
from domain.document import SourceTable
from domain.errors import ModelCallFailed
from domain.gates import TEXT_FIELDS, band_key, band_tables, zoom_diffs
from domain.mapping import ColumnMapping

from .corpus_files import corpus_file
from .test_low_resolution import NO_BALANCE_MD
from .test_use_case import GOOD_MD, RAGGED_MD, FakeOCR, req, scan_pdf, service, statement_pdf

CIRKLE_MD = GOOD_MD.replace("TEST & GRILL DEMO", "CIRKLE K 4711")
CIRCLE_MD = GOOD_MD.replace("TEST & GRILL DEMO", "CIRCLE K 4711")
_ROWS = GOOD_MD.split("|---:|\n", 1)[1].splitlines(keepends=True)
TOP_BAND = GOOD_MD.split("|---:|\n", 1)[0] + "|---:|\n" + "".join(_ROWS[:2])
BOTTOM_BAND = "| " + _ROWS[1].strip()[2:] + "\n|---|---|---|---:|---:|\n" + _ROWS[2]
"""No printed header."""


@dataclass
class TagOCR(FakeOCR):
    """``FakeOCR`` that also records the rendering tag of each call."""

    tags: list[str] | None = None

    def transcribe(self, page: PageImage, *, model: str, repair_context: object = None) -> OCRResult:
        self.tags = [*(self.tags or []), page.tag]
        return super().transcribe(page, model=model, repair_context=repair_context)


def _gate(r):  # type: ignore[no-untyped-def]
    return next(g for g in r.metadata.quality.gates if g.name == "ocr_cross_read")


@pytest.mark.req("REQ-05")
def test_two_agreeing_readings_pass_and_the_second_is_a_zoomed_rendering():
    """A small page reaches the zoom whole: one band. A larger bitmap than the first
    reading.
    """
    ocr = TagOCR([GOOD_MD])
    svc, _, _ = service(ocr)
    r = svc.parse(req("scan.pdf", scan_pdf()))
    assert len(ocr.calls) == 2
    assert ocr.calls[1][2] > ocr.calls[0][2]
    assert ocr.tags == ["page", "band-0"]
    gate = _gate(r)
    assert (gate.passed, gate.applicable) == (True, True)
    assert r.metadata.status == "ok"
    [action] = [a for a in r.metadata.agent_actions if a.step == "ocr_cross_read"]
    assert "zoomed reading in 1 band(s)" in action.outcome


@pytest.mark.req("REQ-05")
def test_an_a4_page_is_read_in_two_overlapping_bands_and_rows_align_across_them():
    """The second band starts below the table header: the model turns its first data row into a header, which goes
    back into the table; the row both bands hold is matched once.

    The normal read at 200 dpi: an A4 page needs two bands for twice the glyph size.
    """
    ocr = TagOCR([GOOD_MD, TOP_BAND, BOTTOM_BAND])
    svc, _, _ = service(ocr)
    svc.reader = FileReader()
    r = svc.parse(req("s.pdf", corpus_file("scan_300dpi.pdf")[1]))
    assert ocr.tags == ["page", "band-0", "band-1"]
    assert _gate(r).passed, _gate(r).detail
    assert r.metadata.status == "ok"
    [action] = [a for a in r.metadata.agent_actions if a.step == "ocr_cross_read"]
    assert "zoomed reading in 2 band(s)" in action.outcome


@pytest.mark.req("REQ-11")
def test_a_misread_description_is_never_a_plain_ok():
    """The measured case: one rendering reads the fictional "CIRKLE K", the other the real brand "CIRCLE K"."""
    for script in ([CIRCLE_MD, CIRKLE_MD], [CIRKLE_MD, CIRCLE_MD]):
        svc, _, _ = service(FakeOCR(script))
        r = svc.parse(req("scan.pdf", scan_pdf()))
        gate = _gate(r)
        assert gate.passed is False
        for part in ("description", "'CIRCLE K 4711'", "'CIRKLE K 4711'"):
            assert part in gate.detail
        assert r.metadata.status == "needs_review"
        assert any(x.startswith("ocr_cross_read:") for x in r.metadata.quality.review_reasons)


@pytest.mark.req("REQ-05")
def test_a_value_date_off_by_one_fails():
    """Voted, still fails."""
    other = GOOD_MD.replace("| 2026-09-29 | 2026-09-28 |", "| 2026-09-29 | 2026-09-27 |")
    svc, _, _ = service(FakeOCR([GOOD_MD, other]))
    r = svc.parse(req("scan.pdf", scan_pdf()))
    assert "value_date: page '2026-09-28', zoom '2026-09-27'" in _gate(r).detail
    assert r.metadata.status == "needs_review"


@pytest.mark.req("REQ-05")
def test_money_is_left_out_when_the_balance_chain_verifies_it():
    """Breaks its own chain; the kept reading's chain holds."""
    other = GOOD_MD.replace("-109,00", "-190,00")
    svc, _, _ = service(FakeOCR([GOOD_MD, other]))
    r = svc.parse(req("scan.pdf", scan_pdf()))
    assert _gate(r).passed
    assert r.metadata.status == "ok"


@pytest.mark.req("REQ-05")
def test_money_is_compared_when_no_balance_chain_verifies_it():
    """Money is part of the alignment key."""
    other = NO_BALANCE_MD.replace("-109,00", "-190,00")
    svc, _, _ = service(FakeOCR([NO_BALANCE_MD, other]))
    r = svc.parse(req("scan.pdf", scan_pdf()))
    assert "row 3: not in the zoomed reading" in _gate(r).detail
    assert "zoomed reading only: 2026-09-29 | 2026-09-28 | TEST & GRILL DEMO | -190,00" in _gate(r).detail
    assert r.metadata.status == "needs_review"


@pytest.mark.req("REQ-05")
def test_a_row_missing_from_the_zoomed_reading_fails():
    other = GOOD_MD.replace("| 2026-09-29 | 2026-09-28 | TEST & GRILL DEMO | -109,00 | 86 586,84 |\n", "")
    svc, _, _ = service(FakeOCR([GOOD_MD, other]))
    r = svc.parse(req("scan.pdf", scan_pdf()))
    assert "row 3: not in the zoomed reading" in _gate(r).detail


@pytest.mark.req("REQ-11")
def test_no_zoomed_reading_fails_the_gate():
    ocr = FakeOCR([GOOD_MD, ModelCallFailed("timed out")])
    svc, _, _ = service(ocr)
    r = svc.parse(req("scan.pdf", scan_pdf()))
    assert "page 1: no zoomed reading" in _gate(r).detail
    assert r.metadata.status == "needs_review"
    [action] = [a for a in r.metadata.agent_actions if a.step == "ocr_cross_read"]
    assert "zoomed read failed" in action.outcome


@pytest.mark.req("REQ-05")
def test_a_photo_is_read_in_zoomed_bands_from_its_own_pixels():
    """205 dpi-equivalent: can end ok. The tie: one rescaled reading."""
    ocr = TagOCR([CIRKLE_MD, CIRCLE_MD])
    svc, _, _ = service(ocr)
    r = svc.parse(req("p.jpg", corpus_file("photo_2400px.jpg")[1]))
    assert ocr.tags == ["page", "band-0", "band-1", "retry"]
    assert all(c[2] > 0 for c in ocr.calls)
    assert r.metadata.status == "needs_review"
    assert "page 'CIRKLE K 4711', zoom 'CIRCLE K 4711', retry 'CIRCLE K 4711'" in _gate(r).detail


@pytest.mark.req("REQ-05")
def test_a_photo_below_120_dpi_is_not_zoomed():
    """A 68 dpi photo fails input_quality whatever its readings say; its bands would only cost calls."""
    ocr = TagOCR([CIRKLE_MD])
    svc, _, _ = service(ocr)
    r = svc.parse(req("p.jpg", corpus_file("photo_800px.jpg")[1]))
    assert ocr.tags == ["page"]
    assert "no zoomed reading (not made: input_quality fails anyway (68 dpi-equivalent" in _gate(r).detail
    assert r.metadata.status == "needs_review"


@pytest.mark.req("REQ-05")
def test_a_clean_300_dpi_page_whose_chain_verifies_is_still_zoomed():
    """The measured case: the 300 dpi scan's chain verifies, yet its full-page reading says "CIRCLE K".
    Skipping the zoom on a verified page would make that a silent ``ok``."""
    ocr = TagOCR([CIRCLE_MD, CIRKLE_MD, CIRKLE_MD])
    svc, _, _ = service(ocr)
    svc.reader = FileReader()
    r = svc.parse(req("s.pdf", corpus_file("scan_300dpi.pdf")[1]))
    assert ocr.tags == ["page", "band-0", "band-1", "retry"]
    assert next(g for g in r.metadata.quality.gates if g.name == "balance_chain").passed
    assert not _gate(r).passed
    assert r.metadata.status == "needs_review"


@pytest.mark.req("REQ-05")
def test_a_retry_is_not_the_second_reading():
    """The page-check retry reads the same scale; the zoomed reading still runs and is what is compared."""
    ocr = TagOCR([RAGGED_MD, GOOD_MD, GOOD_MD])
    svc, _, _ = service(ocr)
    r = svc.parse(req("scan.pdf", scan_pdf()))
    assert ocr.tags == ["page", "retry", "band-0"]
    assert _gate(r).passed
    assert r.metadata.status == "ok"


@pytest.mark.req("REQ-05")
def test_a_page_with_a_text_layer_is_not_cross_read():
    ocr = FakeOCR([GOOD_MD])
    svc, _, _ = service(ocr)
    r = svc.parse(req("s.pdf", statement_pdf(), force_ocr=True))
    assert len(ocr.calls) == 1
    assert _gate(r).applicable is False


MAPPING = ColumnMapping(
    header=["Datum", "Text", "Belopp", "Saldo"], targets=["booking_date", "description", "amount", "balance"]
)


def table(*rows: list[str]) -> list[SourceTable]:
    return [SourceTable(page=1, index=1, header=["Datum", "Text", "Belopp", "Saldo"], rows=list(rows))]


A = ["2026-03-06", "CIRKLE  K 4711", "-1 000,00", "5 000,00"]
B = ["2026-03-07", "BOKHANDELN TESTA", "-500,00", "4 500,00"]
C = ["2026-03-08", "ÅNGSTRÖM", "-100,00", "4 400,00"]


@pytest.mark.req("REQ-05")
def test_zoom_diffs_align_on_keys_and_forgive_only_whitespace():
    """B in both bands. Aligned by key, not by order."""
    first = table(A, B, C)
    same = [table(["2026-03-06", "CIRKLE K 4711 ", "-1000,00", "5000,00"], B), table(B, C)]
    assert zoom_diffs(first, same, MAPPING, ("amount", *TEXT_FIELDS)) == []
    swapped = [table(C, A, B)]
    assert zoom_diffs(first, swapped, MAPPING, TEXT_FIELDS) == []
    misread = [table(A, B), table(B, ["2026-03-08", "ÄNGSTRÖM", "-100,00", "4 400,00"])]
    assert zoom_diffs(first, misread, MAPPING, TEXT_FIELDS) == ["row 3: description 'ÅNGSTRÖM' vs 'ÄNGSTRÖM'"]
    assert zoom_diffs(first, [table(A, C)], MAPPING, TEXT_FIELDS)[0].startswith("row 2: not in the zoomed reading")
    extra = zoom_diffs(table(A), [table(A, B)], MAPPING, TEXT_FIELDS)
    assert extra == ["zoomed reading only: 2026-03-07 | BOKHANDELN TESTA | -500,00 | 4 500,00"]


@pytest.mark.req("REQ-05")
def test_zoom_diffs_loose_alignment_only_when_the_chain_verifies_money():
    """A band that misreads an amount still aligns on date and balance when money is not compared."""
    band = [table(["2026-03-06", "CIRKLE K 4711", "-1 900,00", "5 000,00"])]
    assert zoom_diffs(table(A), band, MAPPING, TEXT_FIELDS) == []
    strict = zoom_diffs(table(A), band, MAPPING, ("amount", *TEXT_FIELDS))
    assert strict[0].startswith("row 1: not in the zoomed reading")


@pytest.mark.req("REQ-05")
def test_zoom_diffs_compare_only_money_on_summary_lines():
    summary = ["", "Utgående saldo", "", "4 400,00"]
    assert zoom_diffs(table(summary), [table(["", "Utgående saldo.", "", "4 400,00"])], MAPPING, TEXT_FIELDS) == []


@pytest.mark.req("REQ-05")
def test_band_tables_put_a_data_row_made_header_back():
    md = (
        "| 2026-03-07 | BOKHANDELN TESTA | -500,00 | 4 500,00 |\n|---|---|---|---|\n| 2026-03-08 | X | -1,00 | 1,00 |\n"
    )
    [t] = band_tables(md, 1)
    assert [r[0] for r in t.rows] == ["2026-03-07", "2026-03-08"]
    [h] = band_tables("| Datum | Text | Belopp | Saldo |\n|---|---|---|---|\n| 2026-03-08 | X | -1,00 | 1,00 |\n", 1)
    assert len(h.rows) == 1
    assert band_key(7, 1) == "debug/band-1-007.md"


def _lines_image() -> Image.Image:
    """A text line: 14 px ink, 16 px gap."""
    img = Image.new("RGB", (1240, 1754), "white")
    draw = ImageDraw.Draw(img)
    for y in range(40, 1700, 30):
        draw.rectangle((40, y, 1200, y + 14), fill="black")
    return img


@pytest.mark.req("REQ-05")
def test_band_edges_overlap_and_fall_between_text_lines():
    """About 8% overlap."""
    img = _lines_image()
    (_, t0, _, b0), (_, t1, _, b1) = band_boxes(img, 2)
    assert (t0, b1) == (0, img.height)
    assert 0.04 * img.height <= b0 - t1 <= 0.16 * img.height
    grey = img.convert("L")
    for edge in (b0, t1):
        assert grey.getpixel((600, edge)) == 255


@pytest.mark.req("REQ-05")
def test_zoomed_bands_reach_the_budget_and_double_the_glyph_size():
    """Glyphs about twice the size of a 2000 px full-page read (1.14x the source). The
    whole page reaches 2x.
    """
    budget = pixel_budget(8192)
    pngs = zoom_bands(_lines_image(), normal_side=2000, max_pixels=budget)
    assert len(pngs) == 2
    for png in pngs:
        w, h = Image.open(io.BytesIO(png)).size
        assert 0.97 * budget <= w * h <= budget
        assert w / 1240 >= 1.9
    assert len(zoom_bands(_lines_image(), normal_side=1000, max_pixels=budget)) == 1


@pytest.mark.req("REQ-05")
def test_render_bands_of_a_format_without_a_bitmap_is_empty():
    """A page with no scan: 300 dpi source."""
    assert FileReader().render_bands(b"a;b\n1;2\n", "x.csv", 1) == []
    assert FileReader().render_bands(corpus_file("photo_800px.jpg")[1], "p.jpg", 2) == []
    assert len(FileReader().render_bands(statement_pdf(), "s.pdf", 1)) == 2
