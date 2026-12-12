"""A photo gets the same balance-repair re-read as a PDF page (render_page decodes images again)."""

from __future__ import annotations

import io

import pytest
from PIL import Image

from adapters.readers import RETRY_MAX_SIDE, FileReader

from .test_use_case import GOOD_MD, WRONG_MD, FakeOCR, req, service


def photo_png(size=(400, 300)) -> bytes:  # type: ignore[no-untyped-def]
    buf = io.BytesIO()
    Image.new("RGB", size, "white").save(buf, format="PNG")
    return buf.getvalue()


@pytest.mark.req("REQ-05")
def test_render_page_decodes_an_image():
    data = photo_png()
    page = FileReader().render_page(data, "p.png", 1)
    assert page is not None
    assert page.number == 1
    assert page.image_png.startswith(b"\x89PNG")
    sharp = FileReader().render_page(photo_png((3000, 200)), "p.png", 1, dpi=300)
    assert sharp is not None
    assert sharp.image_png.startswith(b"\x89PNG")


@pytest.mark.req("REQ-05")
def test_render_page_other_formats_and_missing_page_stay_none():
    assert FileReader().render_page(b"a;b\n1;2\n", "x.csv", 1) is None
    assert FileReader().render_page(photo_png(), "p.png", 2) is None


@pytest.mark.req("REQ-05")
def test_photo_with_broken_balance_is_reread():
    """The photo is 162 dpi on A4, so it is not low-resolution input. The four calls are: read, 2
    zoomed bands, balance repair.
    """
    ocr = FakeOCR([WRONG_MD, GOOD_MD])
    svc, _, _ = service(ocr)
    r = svc.parse(req("photo.png", photo_png((1900, 1300))))
    assert len(ocr.calls) == 4
    assert r.metadata.status == "ok"
    assert not any("can't be re-rendered" in a.outcome for a in r.metadata.agent_actions)


def _side(png: bytes) -> int:
    return max(Image.open(io.BytesIO(png)).size)


@pytest.mark.req("REQ-05")
def test_sharper_reread_of_a_small_photo_is_an_upscale():
    """A photo that fits the normal read has no more pixels of its own. The sharper re-read is a
    Lanczos upscale to the retry dpi on A4. It used to be None, so a low-resolution photo was never
    re-read.
    """
    for size in ((1500, 900), (1900, 900)):
        sharp = FileReader().render_page(photo_png(size), "p.png", 1, dpi=300)
        assert sharp is not None
        assert _side(sharp.image_png) == min(round(300 * 11.69), RETRY_MAX_SIDE)


@pytest.mark.req("REQ-05")
def test_sharper_reread_keeps_native_resolution_up_to_dpi_cap():
    reader = FileReader()
    mid = reader.render_page(photo_png((2400, 200)), "p.png", 1, dpi=300)
    assert mid is not None
    assert _side(mid.image_png) == 2400
    big = reader.render_page(photo_png((5000, 200)), "p.png", 1, dpi=300)
    assert big is not None
    assert _side(big.image_png) == RETRY_MAX_SIDE


@pytest.mark.req("REQ-05")
def test_low_dpi_never_gives_a_larger_bitmap_than_the_normal_read():
    assert FileReader().render_page(photo_png((5000, 200)), "p.png", 1, dpi=100) is None


@pytest.mark.req("REQ-05")
def test_small_photo_balance_repair_still_rereads_with_the_normal_bitmap():
    """The photo is at most max_side and 162 dpi, so it is not upscaled. The four calls are: read, 2
    zoomed bands, balance repair.
    """
    ocr = FakeOCR([WRONG_MD, GOOD_MD])
    svc, _, _ = service(ocr)
    r = svc.parse(req("photo.png", photo_png((1900, 1300))))
    assert len(ocr.calls) == 4
    assert r.metadata.status == "ok"
