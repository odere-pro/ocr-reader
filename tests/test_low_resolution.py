"""Effective resolution per page, Lanczos upscale of low-resolution input, blur and
contrast scores, and the ``input_quality`` gate: a page with rows fails below 120 dpi, blurred or faint; between 120 and
160 dpi it needs every row balance-verified and a zoomed reading."""

from __future__ import annotations

import io
from typing import cast

import pytest
from PIL import Image, ImageDraw, ImageFilter

from adapters.readers import RETRY_MAX_SIDE, FileReader
from adapters.readers.images import (
    OUTPUT_RESERVE_TOKENS,
    PROMPT_TOKENS,
    contrast,
    decode_frames,
    pixel_budget,
    sharpness,
    side_for_pixels,
)
from domain.errors import ModelCallFailed
from domain.input_quality import (
    LOW_DPI,
    LOW_DPI_FLOOR,
    LOW_QUALITY_INPUT,
    MIN_CONTRAST,
    MIN_SHARPNESS,
    PageQuality,
    input_quality_gate,
    quality_warnings,
    zoom_skip_reason,
)

from .corpus_files import corpus_file
from .test_use_case import GOOD_MD, FakeOCR, req, service

NO_BALANCE_MD = """| Reskontradatum | Transaktionsdatum | Text | Belopp |
|---|---|---|---:|
| 2026-09-28 | 2026-09-28 | RÄNTA TESTLÅN | -21 304,16 |
| 2026-09-28 | 2026-09-28 | AMORTERING | -9 000,00 |
| 2026-09-29 | 2026-09-28 | TEST & GRILL DEMO | -109,00 |
"""


OPEN_MD = GOOD_MD.replace("|---:|\n", "|---:|\n| Ingående saldo |  |  |  | 117 000,00 |\n", 1)
"""Row 1 is verifiable through the opening balance row."""


def text_image(size: tuple[int, int]) -> Image.Image:
    img = Image.new("RGB", size, "white")
    draw = ImageDraw.Draw(img)
    for y in range(10, size[1] - 20, 24):
        draw.text((10, y), "2026-03-06 CIRKLE K 4711 -400,28 47 849,72", fill="black")
    return img


def png(img: Image.Image, fmt: str = "PNG") -> bytes:
    buf = io.BytesIO()
    img.save(buf, format=fmt)
    return buf.getvalue()


def _swapped(name: str) -> tuple[bytes, str]:
    fname, data = corpus_file(name)
    return data, fname


def side(data: bytes) -> int:
    return max(Image.open(io.BytesIO(data)).size)


@pytest.mark.req("REQ-05")
def test_small_photo_is_measured_and_upscaled_with_lanczos_to_the_ocr_target():
    """The photo is about 68 dpi-equivalent on A4."""
    [frame] = decode_frames(png(text_image((576, 800))), 2000)
    assert frame.dpi == pytest.approx(800 / 11.69)
    assert frame.upscaled_to == 2000
    assert side(frame.png) == 2000


@pytest.mark.req("REQ-05")
def test_large_photo_is_shrunk_not_upscaled_and_a_sharp_enough_one_is_left_alone():
    """The size is just above the threshold and below max_side."""
    [big] = decode_frames(png(text_image((1728, 2400))), 2000)
    assert (big.upscaled_to, side(big.png)) == (0, 2000)
    near = round(LOW_DPI * 11.69) + 10
    [ok] = decode_frames(png(text_image((near * 2 // 3, near))), 2000)
    assert (ok.upscaled_to, side(ok.png)) == (0, near)


@pytest.mark.req("REQ-05")
def test_photo_page_carries_its_quality_and_the_model_gets_the_upscaled_bitmap():
    """The page measures quality, and the warning appears when the model reads it. Inspect stays light."""
    read = FileReader().read(*_swapped("photo_800px.jpg"))
    [img] = read.images
    assert img.quality.dpi == pytest.approx(68.4, abs=0.1)
    assert img.quality.upscaled_to == 2000
    assert side(img.image_png) == 2000
    assert read.warnings == []


@pytest.mark.req("REQ-05")
def test_exif_rotated_photo_is_upright_and_upscaled():
    read = FileReader().read(*_swapped("photo_exif6.jpg"))
    w, h = Image.open(io.BytesIO(read.images[0].image_png)).size
    assert (w < h, max(w, h)) == (True, 2000)


@pytest.mark.req("REQ-05")
def test_sharper_retry_of_a_low_resolution_photo_is_the_upscaled_bitmap():
    """An 800 px photo has no more pixels of its own, but the retry still gets a larger (upscaled) one.

    The value 2552 is the pixel budget at its aspect.
    """
    data = corpus_file("photo_800px.jpg")[1]
    normal = FileReader().render_page(data, "p.jpg", 1)
    sharp = FileReader().render_page(data, "p.jpg", 1, dpi=300)
    assert normal is not None
    assert sharp is not None
    assert side(normal.image_png) == 2000
    assert side(sharp.image_png) == min(round(300 * 11.69), RETRY_MAX_SIDE, 2552)
    assert sharp.quality.upscaled_to == side(sharp.image_png)


@pytest.mark.req("REQ-05")
def test_scanned_pdf_below_the_threshold_is_rendered_natively_then_upscaled():
    data = corpus_file("scan_100dpi.pdf")[1]
    page = FileReader().render_page(data, "s.pdf", 1)
    assert page is not None
    assert page.quality.dpi == pytest.approx(100, abs=1)
    assert page.quality.upscaled_to == side(page.image_png) == 2000


@pytest.mark.req("REQ-05")
def test_scanned_pdf_at_300_dpi_is_not_upscaled():
    page = FileReader().render_page(corpus_file("scan_300dpi.pdf")[1], "s.pdf", 1)
    assert page is not None
    assert page.quality.dpi == pytest.approx(300, abs=1)
    assert page.quality.upscaled_to == 0


@pytest.mark.req("REQ-05")
def test_blur_score_drops_when_a_page_is_blurred():
    """A blank page gives None: nothing to judge."""
    sharp = text_image((1200, 1700))
    scores = [sharpness(sharp.filter(ImageFilter.GaussianBlur(r))) for r in (0.1, 1, 2, 4)]
    sharp_score = sharpness(sharp)
    assert sharp_score is not None
    assert sharp_score >= MIN_SHARPNESS
    assert all(s is not None for s in scores)
    assert scores == sorted(scores, key=lambda s: s or 0.0, reverse=True)
    last = scores[-1]
    assert last is not None
    assert last < MIN_SHARPNESS
    assert sharpness(Image.new("RGB", (100, 100), "white")) is None


@pytest.mark.req("REQ-05")
def test_blur_score_on_the_corpus():
    """The faint scan is not blurred."""
    blur = FileReader().render_page(corpus_file("scan_blur.pdf")[1], "s.pdf", 1)
    clean = FileReader().render_page(corpus_file("scan_150dpi.pdf")[1], "s.pdf", 1)
    faint = FileReader().render_page(corpus_file("scan_lowcontrast.pdf")[1], "s.pdf", 1)
    scores = [page.quality.sharpness if page else None for page in (blur, clean, faint)]
    blur_s, clean_s, faint_s = scores
    assert blur_s is not None
    assert clean_s is not None
    assert faint_s is not None
    assert blur_s < MIN_SHARPNESS <= min(clean_s, faint_s)


@pytest.mark.req("REQ-05")
def test_contrast_on_the_corpus():
    """Paper minus ink (grey p90 - p0.2): the faint scan is the only corpus page below ``MIN_CONTRAST``.

    A blank page gives None: nothing to judge.
    """
    faint = FileReader().render_page(corpus_file("scan_lowcontrast.pdf")[1], "s.pdf", 1)
    clean = FileReader().render_page(corpus_file("scan_150dpi.pdf")[1], "s.pdf", 1)
    assert faint is not None
    assert clean is not None
    assert faint.quality.contrast is not None
    assert faint.quality.contrast < MIN_CONTRAST <= (clean.quality.contrast or 0)
    [photo] = FileReader().read(*_swapped("photo_800px.jpg")).images
    assert (photo.quality.contrast or 0) >= MIN_CONTRAST
    assert contrast(Image.new("RGB", (50, 50), "white")) is None


@pytest.mark.req("REQ-05")
def test_quality_warnings():
    assert quality_warnings(1, PageQuality(300.0, 1.2, 200.0)) == []
    assert quality_warnings(2, PageQuality()) == []
    low = quality_warnings(3, PageQuality(68.4, 1.2, upscaled_to=2000))
    assert low == [f"page 3: {LOW_QUALITY_INPUT}: low resolution, 68 dpi-equivalent (below {LOW_DPI}), "
                   "upscaled (Lanczos) to 2000 px for the model"]  # fmt: skip
    worst = quality_warnings(4, PageQuality(100.0, 0.1, 91.0, skew_deg=-1.4))
    assert len(worst) == 4
    assert "blurred, sharpness 0.10" in worst[1]
    assert "low contrast, 91 (below 140)" in worst[2]
    assert worst[3] == "page 4: tilted -1.4 degrees, straightened before the model read it"


@pytest.mark.req("REQ-05")
def test_input_quality_gate():
    """Page 2 has no rows. Verified and zoomed pages do not help a failed page."""
    clean, scan150 = PageQuality(300.0, 0.6, 220.0), PageQuality(150.0, 0.6, 211.0)
    assert input_quality_gate({1: clean}, {1}, set(), set()).applicable is False
    assert input_quality_gate({1: clean, 2: scan150}, {1}, set(), set()).applicable is False
    ok = input_quality_gate({1: scan150}, {1}, {1}, {1})
    assert (ok.passed, ok.applicable) == (True, True)
    for verified, zoomed, why in (({1}, set(), "no zoomed reading"), (set(), {1}, "not balance-verified")):
        failed = input_quality_gate({1: scan150}, {1}, verified, zoomed)
        assert (failed.passed, failed.applicable) == (False, True)
        assert why in failed.detail
    floor = PageQuality(LOW_DPI_FLOOR - 1, 0.6, 200.0)
    blurred, faint = PageQuality(150.0, 0.18, 200.0), PageQuality(150.0, 0.6, 89.0)
    for q, why in ((floor, "below 120"), (blurred, "blurred"), (faint, "low contrast 89")):
        failed = input_quality_gate({1: q}, {1}, {1}, {1})
        assert not failed.passed
        assert why in failed.detail
    assert input_quality_gate({1: PageQuality(LOW_DPI_FLOOR, 0.6, 200.0)}, {1}, {1}, {1}).passed


@pytest.mark.req("REQ-05")
def test_zoom_is_skipped_only_where_input_quality_fails_whatever_the_readings_say():
    """The zoomed reading is made on every page that can still end ``ok`` (120 dpi and up, sharp, enough
    contrast; also a clean 300 dpi page whose chain verifies), and skipped only where it cannot change the status.

    Verified and zoomed readings would not have helped.
    """
    keep = (PageQuality(), PageQuality(300.0, 0.68, 220.0), PageQuality(150.0, 0.63, 217.0), PageQuality(120.0))
    assert [zoom_skip_reason(q) for q in keep] == [None] * len(keep)
    skip = {
        PageQuality(68.0, 0.47, 156.0): "68 dpi-equivalent (below 120)",
        PageQuality(150.0, 0.18, 117.0): "blurred, sharpness 0.18",
        PageQuality(150.0, 0.63, 91.0): "low contrast 91",
    }
    for q, why in skip.items():
        assert why in (zoom_skip_reason(q) or "")
        assert not input_quality_gate({1: q}, {1}, {1}, {1}).passed


def _gate(r, name):  # type: ignore[no-untyped-def]
    return next(g for g in r.metadata.quality.gates if g.name == name)


def _not_zoomed(r, ocr: FakeOCR) -> None:  # type: ignore[no-untyped-def]
    """A page whose input fails ``input_quality`` anyway gets no zoomed reading (one call: the read), and
    ``ocr_cross_read`` still fails, saying why: a skipped check never passes."""
    assert len(ocr.calls) == 1
    gate = _gate(r, "ocr_cross_read")
    assert (gate.passed, gate.applicable) == (False, True)
    assert "no zoomed reading (not made: input_quality fails anyway" in gate.detail
    [action] = [a for a in r.metadata.agent_actions if a.step == "ocr_cross_read"]
    assert action.outcome.startswith("not read: input_quality fails anyway")


@pytest.mark.req("REQ-11")
def test_low_resolution_photo_needs_review_even_with_a_verified_balance_chain():
    """A balance chain checks money, not text; below 120 dpi the model misreads whatever two readings agree on
    (measured: 68 dpi photos, 100 dpi scans), so that text is never taken as verified."""
    ocr = FakeOCR([GOOD_MD])
    svc, _, _ = service(ocr)
    r = svc.parse(req("p.jpg", corpus_file("photo_800px.jpg")[1]))
    assert _gate(r, "balance_chain").passed
    _not_zoomed(r, ocr)
    assert any(LOW_QUALITY_INPUT in w for w in r.metadata.quality.warnings)
    assert not _gate(r, "input_quality").passed
    assert r.metadata.status == "needs_review"


@pytest.mark.req("REQ-11")
def test_low_resolution_photo_without_a_balance_chain_is_never_straight_through():
    svc, _, _ = service(FakeOCR([NO_BALANCE_MD]))
    r = svc.parse(req("p.jpg", corpus_file("photo_800px.jpg")[1]))
    gate = _gate(r, "input_quality")
    assert (gate.passed, gate.applicable) == (False, True)
    assert r.metadata.status == "needs_review"
    assert r.metadata.quality.straight_through is False
    assert any(x.startswith("input_quality:") for x in r.metadata.quality.review_reasons)


@pytest.mark.req("REQ-11")
def test_blurred_scan_without_a_balance_chain_needs_review():
    svc, _, _ = service(FakeOCR([NO_BALANCE_MD]))
    r = svc.parse(req("s.pdf", corpus_file("scan_blur.pdf")[1]))
    assert any("blurred" in w for w in r.metadata.quality.warnings)
    assert r.metadata.status == "needs_review"
    assert not _gate(r, "input_quality").passed


@pytest.mark.req("REQ-11")
def test_blurred_scan_needs_review_even_with_a_verified_balance_chain():
    """Measured: both renderings of the blurred corpus scan read "CIRCLE K", so the second reading can't catch it."""
    ocr = FakeOCR([GOOD_MD])
    svc, _, _ = service(ocr)
    r = svc.parse(req("s.pdf", corpus_file("scan_blur.pdf")[1]))
    assert _gate(r, "balance_chain").passed
    _not_zoomed(r, ocr)
    assert not _gate(r, "input_quality").passed
    assert r.metadata.status == "needs_review"


@pytest.mark.req("REQ-05")
def test_sharp_high_resolution_page_has_no_quality_warning():
    svc, _, _ = service(FakeOCR([NO_BALANCE_MD]))
    r = svc.parse(req("s.pdf", corpus_file("scan_300dpi.pdf")[1]))
    assert not any(LOW_QUALITY_INPUT in w for w in r.metadata.quality.warnings)
    assert _gate(r, "input_quality").applicable is False


@pytest.mark.req("REQ-05")
def test_clean_150_dpi_scan_with_verified_rows_and_an_agreeing_zoomed_reading_is_ok():
    """The measured over-flag. Every row balance-verified and the zoomed reading agrees: ``ok``.

    The warning stays as information. The two calls are the read and the zoomed reading (one band,
    because the test reader reads at 72 dpi).
    """
    ocr = FakeOCR([OPEN_MD])
    svc, _, _ = service(ocr)
    r = svc.parse(req("s.pdf", corpus_file("scan_150dpi.pdf")[1]))
    gate = _gate(r, "input_quality")
    assert (gate.passed, gate.applicable) == (True, True)
    assert _gate(r, "ocr_cross_read").passed
    assert any(LOW_QUALITY_INPUT in w for w in r.metadata.quality.warnings)
    assert len(ocr.calls) == 2
    assert r.metadata.status == "ok"


@pytest.mark.req("REQ-11")
def test_150_dpi_scan_needs_review_without_balance_verified_rows():
    svc, _, _ = service(FakeOCR([NO_BALANCE_MD]))
    r = svc.parse(req("s.pdf", corpus_file("scan_150dpi.pdf")[1]))
    assert "not balance-verified" in _gate(r, "input_quality").detail
    assert r.metadata.status == "needs_review"


@pytest.mark.req("REQ-11")
def test_150_dpi_scan_needs_review_without_a_zoomed_reading():
    svc, _, _ = service(FakeOCR([OPEN_MD, ModelCallFailed("timed out")]))
    r = svc.parse(req("s.pdf", corpus_file("scan_150dpi.pdf")[1]))
    assert "no zoomed reading" in _gate(r, "input_quality").detail
    assert r.metadata.status == "needs_review"


@pytest.mark.req("REQ-11")
@pytest.mark.parametrize(("name", "why"), [("scan_lowcontrast.pdf", "low contrast"), ("scan_100dpi.pdf", "below 120")])
def test_faint_or_100_dpi_scan_needs_review_even_when_everything_agrees(name: str, why: str):
    """Measured: both readings of the faint 150 dpi scan say "CIRCLE K"; 100 dpi scans misread Å/Ä. A zoomed
    reading cannot clear them, so none is made."""
    ocr = FakeOCR([OPEN_MD])
    svc, _, _ = service(ocr)
    r = svc.parse(req("s.pdf", corpus_file(name)[1]))
    assert _gate(r, "balance_chain").passed
    _not_zoomed(r, ocr)
    assert why in _gate(r, "input_quality").detail
    assert r.metadata.status == "needs_review"


@pytest.mark.req("REQ-05")
def test_a_tilted_scan_gets_a_warning_with_its_angle():
    svc, _, _ = service(FakeOCR([GOOD_MD]))
    r = svc.parse(req("s.pdf", corpus_file("scan_skew.pdf")[1]))
    assert any("tilted -2.2 degrees" in w for w in r.metadata.quality.warnings)


def tokens_in(data: bytes) -> int:
    """Prompt-token estimate of one bitmap: 32 px per visual token per side, plus the prompt."""
    w, h = Image.open(io.BytesIO(data)).size
    return (w // 32) * (h // 32) + PROMPT_TOKENS


@pytest.mark.req("REQ-27")
def test_pixel_budget_is_derived_from_num_ctx():
    """The budget is about 4.6k visual tokens, and 2540 to 2600 is the long side of A4."""
    assert pixel_budget(8192) // 1024 == 8192 - PROMPT_TOKENS - OUTPUT_RESERVE_TOKENS
    assert side_for_pixels((2100, 2970), pixel_budget(8192)) in range(2540, 2600)
    assert pixel_budget(16384) > pixel_budget(8192)


@pytest.mark.req("REQ-27")
def test_retry_render_of_the_300_dpi_scan_fits_the_context():
    """Before the fix, the render took 8393 visual tokens, and with 812 more it exceeded num_ctx."""
    data = corpus_file("scan_300dpi.pdf")[1]
    reader = FileReader(max_pixels=pixel_budget(8192))
    retry = reader.render_page(data, "s.pdf", 1, dpi=300)
    assert retry is not None
    assert tokens_in(retry.image_png) + OUTPUT_RESERVE_TOKENS <= 8192
    normal = reader.render_page(data, "s.pdf", 1)
    assert normal is not None
    assert tokens_in(normal.image_png) + OUTPUT_RESERVE_TOKENS <= 8192


@pytest.mark.req("REQ-27")
def test_every_bitmap_is_capped_by_the_budget_whatever_the_aspect_or_dpi():
    """The budget is small, so the images stay small but still exceed it. A max_side above the budget
    must not win.
    """
    budget = pixel_budget(4096)
    reader = FileReader(max_side=4000, max_pixels=budget)
    for size in [(1500, 1500), (900, 2400), (500, 300)]:
        data = png(text_image(size))
        for dpi in (None, 300):
            page = reader.render_page(data, "p.png", 1, dpi=dpi)
            if page is not None:
                w, h = Image.open(io.BytesIO(page.image_png)).size
                assert w * h <= budget
        [only] = reader_images(reader, data)
        assert only.size[0] * only.size[1] <= budget


def reader_images(reader: FileReader, data: bytes) -> list[Image.Image]:
    res = reader.read(data, "p.png")
    return [Image.open(io.BytesIO(i.image_png)) for i in res.images]


@pytest.mark.req("REQ-27")
def test_a_smaller_context_gives_a_smaller_bitmap():
    data = corpus_file("scan_300dpi.pdf")[1]
    small = FileReader(max_pixels=pixel_budget(4096)).render_page(data, "s.pdf", 1, dpi=300)
    big = FileReader(max_pixels=pixel_budget(8192)).render_page(data, "s.pdf", 1, dpi=300)
    assert small is not None
    assert big is not None
    assert side(small.image_png) < side(big.image_png)


@pytest.mark.req("REQ-27")
def test_wiring_passes_the_budget_from_num_ctx():
    from wiring import ReaderConfig, build_service

    svc = build_service(ReaderConfig(num_ctx=8192, model="", provider="ollama"))
    assert cast(FileReader, svc.reader).max_pixels == pixel_budget(8192)


@pytest.mark.req("REQ-05")
def test_a_straight_scan_is_not_turned_by_its_estimate_noise():
    """Straight corpus scans estimate about 0.3 degrees; turning a 150 dpi scan by that made the real model read
    "CIRCLE" for "CIRKLE", so only a tilt of ``DESKEW_ROTATE_DEG`` or more is straightened."""
    for name in ("scan_150dpi.pdf", "scan_150dpi.png"):
        page = FileReader().render_page(corpus_file(name)[1], name, 1)
        assert page is not None
        assert page.quality.skew_deg == 0.0
