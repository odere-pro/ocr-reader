"""Read PDF pages: render to PNG and pull the embedded text layer. pdfium and pdfplumber load on first use.

``PdfPage.number`` is 1-based. ``text`` is the text layer, empty for scanned pages. ``image_png`` is empty
when rendering was skipped (``render=False``). ``scan_dpi`` is the resolution of the page's scan image, and
None means not a scan or not rendered. ``sharpness`` is the blur score of the scan as rendered
(``images.sharpness``). ``upscaled_to`` is the long side after a Lanczos upscale of a low-resolution scan.
``skew_deg`` is the tilt removed from a scan before the upscale (0 means level, or not a scan). ``contrast``
is the paper minus ink grey level of the scan as rendered (``images.contrast``). The best image is a pdfium
``PdfImage``, typed as the ``PdfObject`` base. Page sizes are in PDF points (1/72 inch). A page without a scan
image renders at ``ZOOM_SOURCE_DPI`` for its zoomed reading. The light read (inspect) returns upright text,
one line per text row, and pdfplumber-style word boxes (text, x0, x1, top, bottom). ``X_TOLERANCE`` and
``Y_TOLERANCE`` match what ``page_tables`` asks pdfplumber for words. Rotated or skewed text (watermarks,
stamps) is dropped.
"""

from __future__ import annotations

import io
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

from domain.errors import EncryptedFile, InvalidRequest
from domain.gates import LOW_DPI

if TYPE_CHECKING:
    import pypdfium2 as pdfium

PageKind = Literal["digital", "scanned"]


@dataclass(frozen=True)
class Page:
    number: int
    kind: PageKind
    text: str
    image_png: bytes = b""
    scan_dpi: float | None = None
    sharpness: float | None = None
    upscaled_to: int = 0
    skew_deg: float = 0.0
    contrast: float | None = None


def _pdfium(source: Path | bytes) -> pdfium.PdfDocument:
    import pypdfium2 as pdfium
    from pypdfium2 import PdfiumError

    try:
        return pdfium.PdfDocument(source if isinstance(source, bytes) else str(source))
    except PdfiumError as exc:
        if "password" in str(exc).lower():
            raise EncryptedFile("the PDF is password-protected") from exc
        raise


def _plumber(source: Path | bytes):  # type: ignore[no-untyped-def]
    import pdfplumber

    return pdfplumber.open(io.BytesIO(source) if isinstance(source, bytes) else source)


def page_count(path: Path | bytes) -> int:
    pdf = _pdfium(path)
    try:
        return len(pdf)
    finally:
        pdf.close()


def parse_page_range(spec: str | None, total: int) -> list[int]:
    """Parse "1-3,5,8-" into sorted 1-based page numbers."""
    if not spec or not spec.strip():
        return list(range(1, total + 1))
    pages: set[int] = set()
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            a, b = part.split("-", 1)
            start = int(a) if a.strip() else 1
            end = int(b) if b.strip() else total
        else:
            start = end = int(part)
        if start < 1 or end > total or start > end:
            raise ValueError(f"Page range {part!r} is outside 1-{total}")
        pages.update(range(start, end + 1))
    return sorted(pages)


def page_numbers(spec: str | None, total: int) -> list[int]:
    """``parse_page_range`` for callers of the ports: a bad or out-of-range ``pages`` is an ``invalid_request``."""
    try:
        return parse_page_range(spec, total)
    except ValueError as exc:
        raise InvalidRequest(f"pages {spec!r}: {exc}") from exc


def classify(text: str, min_chars: int) -> PageKind:
    """A page with a real text layer is 'digital'; otherwise it is an image ('scanned')."""
    return "digital" if sum(ch.isalnum() for ch in text) >= min_chars else "scanned"


def _scan_image(page: pdfium.PdfPage) -> tuple[Any, float] | None:
    """The page's scan: its largest image object if it covers at least half the page, with its resolution in DPI
    (the lower of the two axes). None for a page without one."""
    import pypdfium2.raw as raw

    width, height = page.get_size()
    best: Any = None
    best_area = 0.0
    for obj in page.get_objects(filter=[raw.FPDF_PAGEOBJ_IMAGE]):
        left, bottom, right, top = obj.get_bounds()
        area = (right - left) * (top - bottom)
        if area > best_area:
            best, best_area = obj, area
    if best is None or best_area < 0.5 * width * height:
        return None
    meta = best.get_metadata()
    dpi = min(meta.horizontal_dpi, meta.vertical_dpi)
    return (best, float(dpi)) if dpi > 0 else None


def _scale(page: pdfium.PdfPage, dpi: int, max_side: int, max_pixels: int | None) -> float:
    """Render scale (pixels per point) of the normal read: ``dpi``, long side at most ``max_side`` and the model pixel
    budget, whatever dpi/max_side say."""
    from adapters.readers.images import side_for_pixels

    width, height = page.get_size()
    if max_pixels:
        max_side = min(max_side or 10**9, side_for_pixels((round(width), round(height)), max_pixels))
    scale = dpi / 72
    return max_side / max(width, height) if max_side and max(width, height) * scale > max_side else scale


def _render_png(page: pdfium.PdfPage, dpi: int, max_side: int, max_pixels: int | None = None) -> dict[str, Any]:
    """Render at ``dpi`` (long side ≤ ``max_side``). A scan below ``LOW_DPI`` is rendered at its own resolution and
    enlarged with Lanczos instead of pdfium's interpolation. Returns ``Page`` fields: the PNG, the scan's DPI,
    sharpness and contrast (None for a page that is not a scan), the upscaled long side (0 = not upscaled) and the
    tilt removed before the upscale in degrees (scans only)."""
    from PIL import Image

    from adapters.readers.images import contrast, deskew, sharpness

    width, height = page.get_size()
    scale = _scale(page, dpi, max_side, max_pixels)
    scan = _scan_image(page)
    native = scan[1] / 72 if scan and scan[1] < LOW_DPI else scale
    bitmap = page.render(scale=min(native, scale))  # type: ignore
    try:
        image = bitmap.to_pil()
        out: dict[str, Any] = {"scan_dpi": scan[1] if scan else None, "upscaled_to": 0, "skew_deg": 0.0}
        if scan:
            out.update(sharpness=sharpness(image), contrast=contrast(image))
            image, out["skew_deg"] = deskew(image)
        if native < scale:
            image = image.resize((round(width * scale), round(height * scale)), Image.Resampling.LANCZOS)
            out["upscaled_to"] = max(image.size)
        buf = io.BytesIO()
        image.save(buf, format="PNG")
        return {**out, "image_png": buf.getvalue()}
    finally:
        bitmap.close()


ZOOM_SOURCE_DPI = 300


def zoom_source(data: bytes, number: int, *, dpi: int, max_side: int, max_pixels: int | None) -> tuple[Any, int]:
    """Page ``number`` levelled at its scan's own resolution (``ZOOM_SOURCE_DPI`` for a page without a scan image),
    and the long side of its normal read (``_render_png`` with ``dpi``, ``max_side``, ``max_pixels``)."""
    from adapters.readers.images import deskew

    pdf = _pdfium(data)
    try:
        page = pdf[number - 1]
        try:
            width, height = page.get_size()
            normal = round(max(width, height) * _scale(page, dpi, max_side, max_pixels))
            scan = _scan_image(page)
            scale = min(scan[1], 2 * ZOOM_SOURCE_DPI) / 72 if scan else ZOOM_SOURCE_DPI / 72
            bitmap = page.render(scale=scale)  # type: ignore
            try:
                image = bitmap.to_pil().convert("RGB")
            finally:
                bitmap.close()
            return (deskew(image)[0] if scan else image), normal
        finally:
            page.close()
    finally:
        pdf.close()


def upright_text(plumber_page) -> str:  # type: ignore[no-untyped-def]
    """Text layer without rotated glyphs (watermarks, stamps), which would otherwise interleave with table lines."""
    from adapters.readers.pdf_layout import _horizontal

    upright = plumber_page.filter(lambda o: o.get("object_type") != "char" or _horizontal(o))
    return upright.extract_text() or ""


def iter_pages(
    path: Path | bytes,
    numbers: list[int],
    *,
    dpi: int = 200,
    max_side: int = 2000,
    min_text_chars: int = 100,
    use_text_layer: bool = True,
    render: bool = True,
    max_pixels: int | None = None,
) -> Iterator[Page]:
    """Yield each page's text layer and kind; with ``render=False`` no bitmap is made (``image_png`` stays empty)."""
    pdf = _pdfium(path)
    try:
        with _plumber(path) as plumber:
            for number in numbers:
                text = ""
                if use_text_layer:
                    text = upright_text(plumber.pages[number - 1])
                kind = classify(text, min_text_chars)
                rendered: dict[str, Any] = {}
                if render:
                    page = pdf[number - 1]
                    try:
                        rendered = _render_png(page, dpi, max_side, max_pixels)
                    finally:
                        page.close()
                yield Page(number, kind, text if kind == "digital" else "", **rendered)
    finally:
        pdf.close()


X_TOLERANCE, Y_TOLERANCE = 1.5, 2.0


@dataclass(frozen=True)
class PeekPage:
    number: int
    text: str
    words: list[dict[str, Any]]


def _upright_chars(page: pdfium.PdfPage) -> list[tuple[str, float, float, float, float]]:
    """(char, x0, x1, top, bottom) of the unrotated glyphs, real spaces as " " (pdfium's generated ones are left
    out); top/bottom measured from the page top."""
    import ctypes

    import pypdfium2.raw as raw

    height = page.get_height()
    textpage = page.get_textpage()
    rect, matrix = raw.FS_RECTF(), raw.FS_MATRIX()
    out = []
    try:
        handle = textpage.raw
        for i in range(raw.FPDFText_CountChars(handle)):
            ch = chr(raw.FPDFText_GetUnicode(handle, i))
            ch = " " if ch.isspace() else ch
            if not ch.isprintable() or raw.FPDFText_IsGenerated(handle, i):
                continue
            raw.FPDFText_GetMatrix(handle, i, ctypes.byref(matrix))
            if abs(matrix.b) >= 0.01 or abs(matrix.c) >= 0.01:
                continue
            raw.FPDFText_GetLooseCharBox(handle, i, ctypes.byref(rect))
            out.append((ch, rect.left, rect.right, height - rect.top, height - rect.bottom))
    finally:
        textpage.close()
    return out


def _words(chars: list[tuple[str, float, float, float, float]]) -> list[list[dict[str, Any]]]:
    """Group glyphs into rows (by top) and words (split at spaces and horizontal gaps), like pdfplumber's
    ``extract_words``."""
    rows: list[list[tuple[str, float, float, float, float]]] = []
    for c in sorted(chars, key=lambda c: c[3]):
        if rows and c[3] - rows[-1][-1][3] <= Y_TOLERANCE:
            rows[-1].append(c)
        else:
            rows.append([c])
    lines = []
    for row in rows:
        words: list[dict[str, Any]] = []
        w: dict[str, Any] | None = None
        for ch, x0, x1, top, bottom in sorted(row, key=lambda c: c[1]):
            if ch == " ":
                w = None
            elif w is not None and x0 - w["x1"] <= X_TOLERANCE:
                w["text"] += ch
                w["x1"], w["top"], w["bottom"] = max(w["x1"], x1), min(w["top"], top), max(w["bottom"], bottom)
            else:
                w = {"text": ch, "x0": x0, "x1": x1, "top": top, "bottom": bottom}
                words.append(w)
        if words:
            lines.append(words)
    return lines


def peek_pages(data: bytes, pages: str | None = None) -> tuple[int, list[PeekPage]]:
    """Page count and, for each selected page, its upright text and word boxes, all from pdfium (fast, no
    pdfplumber, no rendering). Used by ``inspect``; ``parse`` keeps the pdfplumber read."""
    pdf = _pdfium(data)
    try:
        total = len(pdf)
        out = []
        for number in page_numbers(pages, total):
            page = pdf[number - 1]
            try:
                lines = _words(_upright_chars(page))
            finally:
                page.close()
            text = "\n".join(" ".join(w["text"] for w in line) for line in lines)
            out.append(PeekPage(number, text, [w for line in lines for w in line]))
        return total, out
    finally:
        pdf.close()
