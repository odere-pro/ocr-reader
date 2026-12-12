"""Projection-profile deskew: tilt is estimated within 0.3° and removed; level pages are untouched."""

from __future__ import annotations

import io
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from adapters.readers.images import decode_frames, deskew, estimate_skew

CORPUS = Path(__file__).parent / "corpus"
TOL = 0.3


def _page(tilt: float = 0.0) -> Image.Image:
    """A statement-like page of text lines (word blocks), turned by ``tilt`` degrees counter-clockwise."""
    img = Image.new("RGB", (1240, 1754), "white")
    draw = ImageDraw.Draw(img)
    for row in range(40):
        y, x = 120 + row * 38, 100
        while x < 1100:
            width = 30 + (x * 7 + row * 13) % 60
            draw.rectangle([x, y, x + width, y + 14], fill=(20, 20, 20))
            x += width + 18
    return img.rotate(tilt, resample=Image.Resampling.BICUBIC, fillcolor=(255, 255, 255)) if tilt else img


@pytest.mark.req("REQ-05")
@pytest.mark.parametrize("tilt", [-4.0, -2.5, -1.5, -0.4, 0.4, 1.2, 2.5, 4.5])
def test_estimate_skew_recovers_the_correction_within_tolerance(tilt: float) -> None:
    assert estimate_skew(_page(tilt)) == pytest.approx(-tilt, abs=TOL)


@pytest.mark.req("REQ-05")
def test_deskew_levels_the_page() -> None:
    fixed, angle = deskew(_page(2.5))
    assert angle == pytest.approx(-2.5, abs=TOL)
    assert abs(estimate_skew(fixed)) < TOL


@pytest.mark.req("REQ-05")
@pytest.mark.parametrize("tilt", [0.0, 0.1, -0.2])
def test_level_page_is_returned_unchanged(tilt: float) -> None:
    page = _page(tilt)
    fixed, angle = deskew(page)
    assert angle == 0.0
    assert fixed is page


@pytest.mark.req("REQ-05")
def test_blank_page_has_no_skew() -> None:
    assert estimate_skew(Image.new("RGB", (800, 1100), "white")) == 0.0


@pytest.mark.req("REQ-05")
def test_decode_frames_reports_and_removes_the_tilt() -> None:
    buf = io.BytesIO()
    _page(2.0).save(buf, format="PNG")
    (frame,) = decode_frames(buf.getvalue(), measure=False)
    assert frame.skew_deg == pytest.approx(-2.0, abs=TOL)
    assert abs(estimate_skew(Image.open(io.BytesIO(frame.png)))) < TOL


@pytest.mark.req("REQ-05")
def test_decode_frames_level_page_has_zero_skew() -> None:
    buf = io.BytesIO()
    _page().save(buf, format="PNG")
    assert decode_frames(buf.getvalue(), measure=False)[0].skew_deg == 0.0


PHOTOS = ["photo_2400px.jpg", "photo_800px.jpg", "photo_exif3.jpg", "photo_exif6.jpg", "photo_exif8.jpg"]


def _upright(name: str) -> Image.Image:
    from PIL import ImageOps

    return ImageOps.exif_transpose(Image.open(CORPUS / name)).convert("RGB")


@pytest.mark.req("REQ-05")
def test_corpus_photos_are_tilted_one_to_two_degrees_and_agree() -> None:
    angles = [estimate_skew(_upright(name)) for name in PHOTOS]
    assert all(1.0 <= abs(a) <= 2.0 for a in angles), angles
    assert max(angles) - min(angles) <= TOL, angles  # one generator tilt, whatever the size or EXIF turn


def _render(name: str, scale: float = 2.0) -> Image.Image:
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(str(CORPUS / name))
    try:
        return pdf[0].render(scale=scale).to_pil()  # pyright: ignore[reportArgumentType]  # pdfium accepts a float scale
    finally:
        pdf.close()


@pytest.mark.req("REQ-05")
def test_scan_skew_pdf_is_tilted_about_2_5_degrees() -> None:
    assert abs(estimate_skew(_render("scan_skew.pdf"))) == pytest.approx(2.5, abs=TOL)


@pytest.mark.req("REQ-05")
@pytest.mark.parametrize("name", ["scan_150dpi.pdf", "scan_300dpi.pdf"])
def test_straight_corpus_scans_are_level_within_tolerance(name: str) -> None:
    assert abs(estimate_skew(_render(name))) <= TOL
