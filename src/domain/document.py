"""What a reader hands to the core: pages/sheets with text and tables. Pure data, no I/O."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

PageMethod = Literal["text", "ocr", "ocr+text_layer", "sheet"]


@dataclass
class SourceTable:
    page: int
    """1-based page or sheet number."""
    index: int
    """1-based table index within the page."""
    header: list[str]
    rows: list[list[str]]
    caption: str | None = None
    first_row: int = 1
    """Source row number of rows[0] when the rows are contiguous."""
    row_numbers: list[int] | None = None
    """Explicit source row numbers for spreadsheets and CSV. They override first_row."""

    def row_number(self, offset: int) -> int:
        if self.row_numbers and offset < len(self.row_numbers):
            return self.row_numbers[offset]
        return self.first_row + offset


@dataclass
class DocPage:
    number: int
    method: PageMethod
    text: str = ""
    """Text layer, OCR markdown or sheet preamble. Bank detection uses it."""
    tables: list[SourceTable] = field(default_factory=list)
    name: str | None = None
    """Sheet name."""
    model: str | None = None
    seconds: float = 0.0
    attempts: int = 1
    warnings: list[str] = field(default_factory=list)
    account: str | None = None
    """Bank files only: the account of this statement. Never logged."""
    currency: str | None = None
    """Bank files only: the currency of the statement."""
    account_number: str | None = None
    """Bank files only: the number alone, when account holds more."""
    bic: str | None = None
    """Bank files only: the bank that keeps the account, as the statement says."""
    issuer: str | None = None
    """Bank files only: the name of the bank that made the file, as its sign-on says."""
    is_unclear: bool = False
    """Bank files only: true when the statement names two accounts or currencies, or has entries in one it does not
    name."""
    pending: int = 0
    """Bank files only: entries that the bank marks as not booked yet."""


@dataclass
class Document:
    pages: list[DocPage] = field(default_factory=list)

    @property
    def text(self) -> str:
        return "\n\n".join(p.text for p in self.pages if p.text)

    @property
    def tables(self) -> list[SourceTable]:
        return [t for p in self.pages for t in p.tables]
