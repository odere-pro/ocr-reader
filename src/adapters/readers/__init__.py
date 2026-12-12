"""``DocumentReader`` adapter: any supported file → ``ReadResult`` (tables ready, or page images for OCR).

``to_png`` is re-exported: the PNG-only decode. ``RETRY_MAX_SIDE`` is the longest side of the sharper-retry
bitmap. A corrupt file surfaces as a library-specific error. A corrupt or unsupported file gives no zoomed
reading, and the gate reports it. It also gives no bitmap, and the caller reports no image to read. The retry
limit is at least ``max_side`` and at most ``RETRY_MAX_SIDE``, and ``fit`` then applies the pixel budget. A
page that is its own pixels goes up to the limit. The digital read makes no bitmaps. A page is rendered only
if the model must read it (``render_page``). Layout extraction is an optimisation, so OCR still covers the
page when it fails.
"""

from __future__ import annotations

import io

from adapters.readers.bank_files import join_accounts, statement_page
from adapters.readers.detect import sniff
from adapters.readers.images import (
    A4_LONG_IN,
    MAX_PIXELS,
    Frame,
    decode_frames,
    decode_source,
    dpi_equivalent,
    pixel_budget,
    read_side,
    register_heif,
    zoom_bands,
)
from adapters.readers.images import to_png as to_png
from adapters.readers.sheets import read_ods, read_xls, read_xlsb, read_xlsx
from adapters.readers.text import decode, detect_delimiter, read_delimited, read_fixed_width
from application.ports import PageImage, ReadResult
from domain.document import DocPage, SourceTable
from domain.errors import EmptyFile, EncryptedFile, FileTooLarge, InvalidRequest, UnsupportedFile
from domain.gates import LOW_DPI, PageQuality
from domain.layout import find_table

BANK_FORMATS = {"camt053", "ofx", "mt940"}
SHEET_READERS = {"xlsx": read_xlsx, "xlsb": read_xlsb, "xls": read_xls, "ods": read_ods}
MAX_PDF_PAGES = 500
RETRY_MAX_SIDE = 2600


def grid_page(number: int, grid: list[list[str]], name: str | None = None) -> DocPage:
    found = find_table(grid)
    if found is None:
        text = "\n".join(" ".join(c for c in row if c) for row in grid if any(row))
        return DocPage(number=number, method="sheet", name=name, text=text, warnings=["no transaction table found"])
    table = SourceTable(
        page=number,
        index=1,
        header=found.header,
        rows=found.rows,
        caption=found.preamble[-1] if found.preamble else None,
        row_numbers=found.row_numbers,
    )
    return DocPage(number=number, method="sheet", name=name, text="\n".join(found.preamble), tables=[table])


def _empty_page(kind: str) -> DocPage:
    return DocPage(number=1, method="sheet", warnings=[f"no transactions found in {kind} file"])


class FileReader:
    def __init__(
        self,
        *,
        dpi: int = 200,
        max_side: int = 2000,
        min_text_chars: int = 100,
        max_bytes: int = 50 * 1024 * 1024,
        max_pages: int = MAX_PDF_PAGES,
        max_pixels: int | None = None,
    ) -> None:
        """``max_pixels``: the model pixel budget capping every bitmap (``pixel_budget(num_ctx)``; None: the
        8192-token default)."""
        self.dpi, self.max_side, self.min_text_chars, self.max_bytes = dpi, max_side, min_text_chars, max_bytes
        self.max_pages = max_pages
        self.max_pixels = max_pixels or pixel_budget(8192)

    def read(self, data: bytes, filename: str, *, pages: str | None = None, preview: bool = False) -> ReadResult:
        """``preview=True`` is the light read for ``inspect``: PDF text and words come from pdfium (no pdfplumber) and
        photos are only opened to count frames (no decode, ``image_png`` stays empty). Other formats read in full."""
        if not data:
            raise EmptyFile(f"{filename} is empty")
        if len(data) > self.max_bytes:
            raise FileTooLarge(f"{filename} is {len(data)} bytes; limit {self.max_bytes}")
        file_type, mime = sniff(data, filename)
        result = ReadResult(file_type=file_type, mime=mime)
        try:
            self._read_as(file_type, data, pages, preview, result)
        except (UnsupportedFile, EmptyFile, EncryptedFile, FileTooLarge, InvalidRequest):
            raise
        except Exception as exc:
            raise UnsupportedFile(f"{filename}: cannot read as {file_type} ({type(exc).__name__}: {exc})") from exc
        return result

    def _read_as(self, file_type: str, data: bytes, pages: str | None, preview: bool, result: ReadResult) -> None:
        if file_type == "pdf":
            (self._peek_pdf if preview else self._read_pdf)(data, pages, result)
        elif file_type == "image":
            self._read_image(data, pages, preview, result)
        elif file_type == "spreadsheetml":
            from adapters.readers.spreadsheetml import read_spreadsheetml

            self._read_sheets(data, file_type, result, read_spreadsheetml)
        elif file_type in SHEET_READERS:
            self._read_sheets(data, file_type, result)
        elif file_type in BANK_FORMATS:
            self._read_bank_format(data, file_type, result)
        elif file_type == "html":
            self._read_html(data, result)
        else:
            self._read_text(data, result)

    def render_page(self, data: bytes, filename: str, page: int, *, dpi: int | None = None) -> PageImage | None:
        """Render one PDF page (or decode one image frame); ``dpi=None`` is the normal read resolution, a number is
        a sharper retry. Other formats have no bitmap: None."""
        if not data.startswith(b"%PDF"):
            return self._decode_image_page(data, filename, page, sharp_dpi=dpi)
        from adapters.readers.pdf import iter_pages

        if dpi is None:
            dpi, max_side = self.dpi, self.max_side
        else:
            max_side = max(self.max_side, min(dpi * 12, RETRY_MAX_SIDE))
        [p] = list(
            iter_pages(
                data, [page], dpi=dpi, max_side=max_side, min_text_chars=self.min_text_chars, max_pixels=self.max_pixels
            )
        )
        quality = PageQuality(p.scan_dpi, p.sharpness, p.contrast, p.upscaled_to, p.skew_deg)
        return PageImage(p.number, p.image_png, p.text, quality=quality)

    def render_bands(self, data: bytes, filename: str, page: int) -> list[PageImage]:
        """The zoomed reading of a page (``images.zoom_bands``), from the scan or photo frame at its own resolution,
        levelled; tagged ``band-0``, ``band-1``. [] for a page or format without a bitmap."""
        try:
            if data.startswith(b"%PDF"):
                from adapters.readers.pdf import zoom_source

                source, normal = zoom_source(
                    data, page, dpi=self.dpi, max_side=self.max_side, max_pixels=self.max_pixels
                )
            else:
                img = decode_source(data, page) if sniff(data, filename)[0] == "image" else None
                if img is None:
                    return []
                source = img
                normal = read_side(img.size, dpi_equivalent(img.size), self.max_side, self.max_pixels)
            bands = zoom_bands(source, normal, self.max_pixels)
        except Exception:
            return []
        return [PageImage(page, png, tag=f"band-{k}") for k, png in enumerate(bands)]

    def _decode_image_page(self, data: bytes, filename: str, page: int, *, sharp_dpi: int | None) -> PageImage | None:
        """A photo/scan frame again, at ``sharp_dpi`` on A4 (None: the normal read). See ``_image_sizes``."""
        try:
            file_type, _ = sniff(data, filename)
            if file_type != "image":
                return None
            sizes = self._image_sizes(_frame_side(data, page), sharp_dpi)
            if sizes is None:
                return None
            frames = decode_frames(data, sizes[0], upscale_side=sizes[1], measure=False, max_pixels=self.max_pixels)
        except Exception:
            return None
        if not 1 <= page <= len(frames):
            return None
        return _frame_page(page, frames[page - 1])

    def _image_sizes(self, side: int, dpi: int | None) -> tuple[int, int | None] | None:
        """(max side, upscale side) to decode a frame whose long side is ``side`` at ``dpi``; None when that bitmap
        would be the normal read's. A low-resolution frame (upscaled by the normal read) at or below its own dpi: the
        frame as it is, not upscaled (the second reading of ``ocr_cross_read``). A sharper retry may use up to
        ``max(max_side, dpi * 12)`` px (the PDF rule): a large frame keeps more of its own pixels, a frame that fits
        the normal read is upscaled (Lanczos) to ``dpi`` on A4, beyond the normal read's ``max_side``."""
        if dpi is None:
            return self.max_side, None
        if side / A4_LONG_IN < LOW_DPI and dpi <= side / A4_LONG_IN:
            return side, 0
        limit = max(self.max_side, min(dpi * 12, RETRY_MAX_SIDE))
        upscale = min(limit, round(dpi * A4_LONG_IN))
        if limit <= self.max_side:
            return None
        if side > self.max_side:
            return limit, None
        return (limit, upscale) if upscale > self.max_side else None

    def _read_image(self, data: bytes, pages: str | None, preview: bool, result: ReadResult) -> None:
        """``max_pages`` caps the frames (before any decode) and ``pages`` picks the frames to decode."""
        from adapters.readers.pdf import page_numbers

        total = _frame_count(data)
        if total > self.max_pages:
            raise FileTooLarge(f"image has {total} frames; limit {self.max_pages}")
        numbers = page_numbers(pages, total)
        if preview:
            result.images = [PageImage(i, b"") for i in numbers]
        else:
            frames = decode_frames(data, self.max_side, max_pixels=self.max_pixels, only=numbers)
            result.images = [_frame_page(i, f) for i, f in zip(numbers, frames, strict=True)]
        result.pages = total

    def _read_sheets(self, data: bytes, file_type: str, result: ReadResult, reader=None) -> None:
        for i, (name, grid) in enumerate((reader or SHEET_READERS[file_type])(data), start=1):
            result.sheets.append(name)
            if any(any(row) for row in grid):
                result.document.pages.append(grid_page(i, grid, name))

    def _read_pdf(self, data: bytes, pages: str | None, result: ReadResult) -> None:
        from adapters.readers.pdf import iter_pages, page_count, page_numbers

        total = page_count(data)
        if total > self.max_pages:
            raise FileTooLarge(f"PDF has {total} pages; limit {self.max_pages}")
        result.pages = total
        numbers = page_numbers(pages, total)
        for p in iter_pages(data, numbers, min_text_chars=self.min_text_chars, render=False):
            result.images.append(PageImage(p.number, b"", p.text))
        digital = [img for img in result.images if img.text_layer]
        if digital:
            import pdfplumber

            from adapters.readers.pdf_layout import page_tables

            with pdfplumber.open(io.BytesIO(data)) as pdf:
                for img in digital:
                    try:
                        img.tables = page_tables(pdf.pages[img.number - 1], img.number)
                    except Exception as exc:
                        result.warnings.append(f"page {img.number}: text-layer table extraction failed ({exc})")

    def _peek_pdf(self, data: bytes, pages: str | None, result: ReadResult) -> None:
        """Light PDF read: every page's text layer and tables from pdfium's character boxes (no pdfplumber)."""
        from adapters.readers.pdf import classify, peek_pages
        from adapters.readers.pdf_layout import tables_from_words

        total, peeked = peek_pages(data, pages)
        result.pages = total
        for p in peeked:
            digital = classify(p.text, self.min_text_chars) == "digital"
            img = PageImage(p.number, b"", p.text if digital else "")
            if digital:
                try:
                    img.tables = tables_from_words(p.words, p.number)
                except Exception as exc:
                    result.warnings.append(f"page {p.number}: text-layer table extraction failed ({exc})")
            result.images.append(img)

    def _read_text(self, data: bytes, result: ReadResult) -> None:
        text, result.encoding = decode(data)
        delimiter = detect_delimiter(text)
        if delimiter:
            grid = read_delimited(text, delimiter)
            result.delimiter = delimiter
            result.file_type = "csv"
        else:
            grid = read_fixed_width(text)
            result.file_type = "txt"
            result.mime = "text/plain"
        result.document.pages.append(grid_page(1, grid))
        result.pages = 1

    def _read_bank_format(self, data: bytes, file_type: str, result: ReadResult) -> None:
        """CAMT.053 / OFX / MT940: parsed straight to tables, no model involved."""
        if file_type == "mt940":
            from adapters.readers.mt940 import read_mt940

            result.document = read_mt940(data)
        else:
            if file_type == "camt053":
                from adapters.readers.camt053 import read_statements
            else:
                from adapters.readers.ofx import read_statements

            pages = [statement_page(i, s) for i, s in enumerate(read_statements(data), start=1)]
            result.document.pages = pages or [_empty_page(file_type)]
            result.warnings.extend(f"statement {p.number}: {w}" for p in pages for w in p.warnings)
        result.document.pages = join_accounts(result.document.pages)
        result.pages = len(result.document.pages)
        if not result.document.tables:
            result.warnings.append(f"no transactions in {file_type} file")

    def _read_html(self, data: bytes, result: ReadResult) -> None:
        from domain.markdown_tables import find_tables

        text, result.encoding = decode(data)
        for i, t in enumerate(find_tables(text), start=1):
            result.document.pages.append(grid_page(i, [t.header, *t.rows]))
        result.pages = len(result.document.pages)
        if not result.document.pages:
            result.warnings.append("no tables in HTML file")


def _frame_page(number: int, frame: Frame) -> PageImage:
    quality = PageQuality(frame.dpi, frame.sharpness, frame.contrast, frame.upscaled_to, frame.skew_deg)
    return PageImage(number, frame.png, quality=quality)


def _frame_count(data: bytes) -> int:
    """Frames in an image file, read from its header only (no pixel decode)."""
    from PIL import Image

    register_heif()
    Image.MAX_IMAGE_PIXELS = MAX_PIXELS
    with Image.open(io.BytesIO(data)) as img:
        return getattr(img, "n_frames", 1)


def _frame_side(data: bytes, page: int) -> int:
    """Longest side in pixels of image frame ``page`` (1-based); 0 when there is no such frame."""
    from PIL import Image

    register_heif()
    Image.MAX_IMAGE_PIXELS = MAX_PIXELS
    with Image.open(io.BytesIO(data)) as img:
        if not 1 <= page <= getattr(img, "n_frames", 1):
            return 0
        img.seek(page - 1)
        return max(img.size)
