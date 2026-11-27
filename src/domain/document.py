"""What a reader hands to the core: pages/sheets with text and tables. Pure data, no I/O."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

PageMethod = Literal["text", "ocr", "ocr+text_layer", "sheet"]


@dataclass
class SourceTable:
    page: int  # 1-based page or sheet number
    index: int  # 1-based table index within the page
    header: list[str]
    rows: list[list[str]]
    caption: str | None = None
    first_row: int = 1  # source row number of rows[0] when rows are contiguous
    row_numbers: list[int] | None = None  # explicit source row numbers (spreadsheets/CSV), overrides first_row

    def row_number(self, offset: int) -> int:
        if self.row_numbers and offset < len(self.row_numbers):
            return self.row_numbers[offset]
        return self.first_row + offset


@dataclass
class DocPage:
    number: int
    method: PageMethod
    text: str = ""  # text layer / OCR markdown / sheet preamble — used for bank detection
    tables: list[SourceTable] = field(default_factory=list)
    name: str | None = None  # sheet name
    model: str | None = None
    seconds: float = 0.0
    attempts: int = 1
    warnings: list[str] = field(default_factory=list)
    account: str | None = None  # bank files: the account this statement is of (never logged)
    currency: str | None = None  # bank files: the statement's own currency
    account_number: str | None = None  # bank files: the number alone, when ``account`` holds more than it
    bic: str | None = None  # bank files: the bank that keeps the account, as the statement says
    issuer: str | None = None  # bank files: the name of the bank that made the file, as its sign-on says
    is_unclear: bool = False  # bank files: names two accounts or currencies, or entries in one it does not name
    pending: int = 0  # bank files: entries the bank marks as not booked yet


@dataclass
class Document:
    pages: list[DocPage] = field(default_factory=list)

    @property
    def text(self) -> str:
        return "\n\n".join(p.text for p in self.pages if p.text)

    @property
    def tables(self) -> list[SourceTable]:
        return [t for p in self.pages for t in p.tables]
