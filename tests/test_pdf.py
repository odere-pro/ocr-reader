import pytest

from adapters.readers.pdf import classify, iter_pages, page_count, parse_page_range


@pytest.mark.req("REQ-04")
def test_parse_page_range():
    assert parse_page_range(None, 4) == [1, 2, 3, 4]
    assert parse_page_range("1-2, 4", 5) == [1, 2, 4]
    assert parse_page_range("3-", 5) == [3, 4, 5]
    assert parse_page_range("-2", 5) == [1, 2]
    with pytest.raises(ValueError, match="outside 1-5"):
        parse_page_range("6", 5)
    with pytest.raises(ValueError, match="outside 1-5"):
        parse_page_range("3-1", 5)


@pytest.mark.req("REQ-04")
def test_classify():
    assert classify("a" * 100, 100) == "digital"
    assert classify("  12 \n", 100) == "scanned"


@pytest.mark.req("REQ-04")
def test_digital_page(digital_pdf):
    assert page_count(digital_pdf) == 1
    [page] = list(iter_pages(digital_pdf, [1], dpi=100))
    assert page.kind == "digital"
    assert "12,345" in page.text
    assert page.image_png.startswith(b"\x89PNG")


@pytest.mark.req("REQ-04")
def test_scanned_page(scanned_pdf):
    [page] = list(iter_pages(scanned_pdf, [1], dpi=100))
    assert page.kind == "scanned"
    assert page.text == ""


@pytest.mark.req("REQ-04")
def test_text_layer_can_be_disabled(digital_pdf):
    [page] = list(iter_pages(digital_pdf, [1], dpi=72, use_text_layer=False))
    assert page.kind == "scanned"


@pytest.mark.req("REQ-04")
def test_max_side_limits_image(digital_pdf):
    from io import BytesIO

    from PIL import Image

    [page] = list(iter_pages(digital_pdf, [1], dpi=600, max_side=800))
    assert max(Image.open(BytesIO(page.image_png)).size) <= 801


@pytest.mark.req("REQ-04")
def test_render_false_skips_the_bitmap(digital_pdf, scanned_pdf):
    [digital] = list(iter_pages(digital_pdf, [1], dpi=100, render=False))
    assert digital.kind == "digital"
    assert "12,345" in digital.text
    assert digital.image_png == b""
    [scanned] = list(iter_pages(scanned_pdf, [1], dpi=100, render=False))
    assert scanned.kind == "scanned"
    assert scanned.image_png == b""
