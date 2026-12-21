from __future__ import annotations

import ctypes
import io
import random
import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c
from PIL import Image

from evaltask.scan_data import LAYOUTS, ROWS_PER_PAGE, SCANS, SEED, ScanDoc, ScanRow, documents, report_truth, truth_csv

PAGE_W, PAGE_H = 595, 842
LEFT, TOP, LINE = 40, 780, 22
SIZE = 9.0
CHAR_W = 0.6
FIXED = datetime(2026, 1, 1, tzinfo=UTC).utctimetuple()


def money(value: Decimal) -> str:
    sign = "-" if value < 0 else ""
    whole, cents = f"{abs(value):.2f}".split(".")
    groups = f"{int(whole):,}".replace(",", " ")
    return f"{sign}{groups},{cents}"


class _Page:
    def __init__(self, pdf: pdfium.PdfDocument, font_name: str) -> None:
        self.pdf, self.page = pdf, pdf.new_page(PAGE_W, PAGE_H)
        self.fonts = {
            name: pdfium_c.FPDFText_LoadStandardFont(pdf.raw, name.encode()) for name in (font_name, "Helvetica-Bold")
        }
        self.font = font_name

    def text(self, value: str, x: float, y: float, size: float = SIZE, font: str | None = None) -> None:
        obj = pdfium_c.FPDFPageObj_CreateTextObj(self.pdf.raw, self.fonts[font or self.font], size)
        buf = ctypes.create_string_buffer((value + "\0").encode("utf-16-le"))
        pdfium_c.FPDFText_SetText(obj, ctypes.cast(buf, ctypes.POINTER(ctypes.c_ushort)))
        pdfium_c.FPDFPageObj_Transform(obj, 1, 0, 0, 1, x, y)
        pdfium_c.FPDFPage_InsertObject(self.page.raw, obj)

    def cells(self, values: Sequence[str], widths: Sequence[int], y: float) -> None:
        x = LEFT
        for value, width in zip(values, widths, strict=True):
            size = min(SIZE, width / max(CHAR_W * len(value), 1))
            self.text(value, x, y, size)
            x += width


def _cells(doc: ScanDoc, row: ScanRow) -> list[str]:
    date_text = row.booking.isoformat()
    if doc.layout == "refs":
        return [
            date_text,
            row.value.isoformat(),
            row.description,
            row.reference,
            money(row.amount),
            money(row.balance),
        ]
    if doc.layout == "split":
        out, into = (money(-row.amount), "") if row.amount < 0 else ("", money(row.amount))
        return [date_text, row.description, out, into, money(row.balance)]
    return [date_text, row.description, money(row.amount), money(row.balance)]


def _balance_line(doc: ScanDoc, label: str, value: Decimal) -> list[str]:
    width = len(LAYOUTS[doc.layout].columns)
    return ["", label, *[""] * (width - 3), money(value)]


def _head(page: _Page, doc: ScanDoc, number: int) -> float:
    page.text(doc.bank, LEFT, TOP, 16, "Helvetica-Bold")
    page.text(f"Kontoutdrag   Sida {number} av {doc.pages}", LEFT, TOP - 24, 11)
    page.text(f"Konto: {doc.account}   Valuta: SEK", LEFT, TOP - 42)
    page.text(f"Period: {doc.start.isoformat()} - {doc.end.isoformat()}", LEFT, TOP - 58)
    layout = LAYOUTS[doc.layout]
    page.cells(layout.columns, layout.widths, TOP - 90)
    return TOP - 90 - LINE


def _pdf(doc: ScanDoc) -> pdfium.PdfDocument:
    pdf = pdfium.PdfDocument.new()
    widths = LAYOUTS[doc.layout].widths
    for number in range(1, doc.pages + 1):
        page = _Page(pdf, LAYOUTS[doc.layout].font)
        y = _head(page, doc, number)
        if number == 1:
            page.cells(_balance_line(doc, "Ingående saldo", doc.opening), widths, y)
            y -= LINE
        for row in doc.rows[(number - 1) * ROWS_PER_PAGE : number * ROWS_PER_PAGE]:
            page.cells(_cells(doc, row), widths, y)
            y -= LINE
        if number == doc.pages:
            page.cells(_balance_line(doc, "Utgående saldo", doc.closing), widths, y)
        pdfium_c.FPDFPage_GenerateContent(page.page.raw)
    return pdf


def _scan(image: Image.Image, doc: ScanDoc, rng: random.Random) -> Image.Image:
    turned = image.rotate(doc.skew, resample=Image.Resampling.BICUBIC, fillcolor=255)
    pixels = turned.load()
    if pixels is None:
        return turned
    for _ in range(doc.noise * 400):
        pixels[rng.randrange(turned.width), rng.randrange(turned.height)] = rng.randint(0, 140)
    return turned


def _bitmap(page: pdfium.PdfPage, scale: float) -> Image.Image:
    renderer: Any = page
    return renderer.render(scale=scale).to_pil().convert("L")


def render(doc: ScanDoc) -> bytes:
    pdf = _pdf(doc)
    rng = random.Random(f"{SEED}:{doc.name}")  # noqa: S311
    scale = doc.dpi / 72
    pages = [_scan(_bitmap(pdf[i], scale), doc, rng) for i in range(len(pdf))]
    buf = io.BytesIO()
    if doc.suffix == ".png":
        pages[0].save(buf, "PNG", dpi=(doc.dpi, doc.dpi))
    else:
        pages[0].save(
            buf,
            "PDF",
            save_all=True,
            append_images=pages[1:],
            resolution=doc.dpi,
            quality=85,
            creationDate=FIXED,
            modDate=FIXED,
        )
    return buf.getvalue()


def build_scans(seed: int = SEED) -> dict[str, bytes]:
    files: dict[str, bytes] = {}
    for doc in documents(seed):
        name = f"{doc.name}{doc.suffix}"
        files[name] = render(doc)
        files[f"{name}.truth.csv"] = truth_csv(doc)
        files[f"{name}.report.json"] = report_truth(doc)
    return files


def write(dest: Path = SCANS) -> list[str]:
    dest.mkdir(parents=True, exist_ok=True)
    files = build_scans()
    for name, blob in files.items():
        (dest / name).write_bytes(blob)
    return sorted(files)


if __name__ == "__main__":
    print(f"wrote {len(write())} files to {SCANS}")
    sys.exit(0)
