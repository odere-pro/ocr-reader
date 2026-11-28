"""``InspectStatement``: what a file is (format, bank, table header) with no model calls.

Runs the reader only (security checks, magic-byte detection, text layers), then the bank rules and the header of the
main transaction table. Pages without a usable text layer are listed, never sent to the vision model.
"""

from __future__ import annotations

import hashlib

from application.ports import BankRegistry, DocumentReader, InspectResult
from domain.banks import detect_bank, header_text
from domain.document import SourceTable
from domain.layout import looks_like_data
from domain.mapping import header_signature
from domain.recipe import BANK_FILE_KINDS
from domain.statement_codes import statement_codes


def main_layout(tables: list[SourceTable]) -> list[SourceTable]:
    """The transaction table layout: tables sharing the header with the most data rows; [] if none looks like data."""
    groups: dict[str, list[SourceTable]] = {}
    for t in tables:
        if any(looks_like_data(r) for r in t.rows[:10]):
            groups.setdefault(header_signature(t.header), []).append(t)
    if not groups:
        return []
    return max(groups.values(), key=lambda g: sum(len(t.rows) for t in g))


def inspect_document(reader: DocumentReader, banks: BankRegistry, data: bytes, filename: str) -> InspectResult:
    read = reader.read(data, filename, preview=True)  # light read: no pdfplumber, no image decode
    pages = list(read.document.pages)
    tables = [t for p in pages for t in p.tables] + [t for img in read.images for t in img.tables]
    head = "\n".join(header_text(p.text) for p in pages[:1])
    if read.images:
        head += "\n" + "\n".join(header_text(img.text_layer) for img in read.images[:1])
    codes = statement_codes(pages) if read.file_type in BANK_FILE_KINDS else None
    bank = detect_bank(head, [t.header for t in tables], banks.rules(), codes).info
    main = main_layout(tables)
    return InspectResult(
        filename=filename,
        file_type=read.file_type,
        mime=read.mime,
        size_bytes=len(data),
        sha256=hashlib.sha256(data).hexdigest(),
        encoding=read.encoding,
        delimiter=read.delimiter,
        pages=read.pages,
        sheets=read.sheets,
        bank=bank,
        header=list(main[0].header) if main else [],
        tables=len(tables),
        data_rows=sum(len(t.rows) for t in main),
        needs_ocr_pages=[img.number for img in read.images if not img.tables],
        warnings=list(read.warnings),
    )
