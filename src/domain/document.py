from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

PageMethod = Literal["text", "ocr", "ocr+text_layer", "sheet"]


@dataclass
class SourceTable:
    page: int
    index: int
    header: list[str]
    rows: list[list[str]]
    caption: str | None = None
    first_row: int = 1
    row_numbers: list[int] | None = None

    def row_number(self, offset: int) -> int:
        if self.row_numbers and offset < len(self.row_numbers):
            return self.row_numbers[offset]
        return self.first_row + offset


@dataclass
class DocPage:
    number: int
    method: PageMethod
    text: str = ""
    tables: list[SourceTable] = field(default_factory=list)
    name: str | None = None
    model: str | None = None
    seconds: float = 0.0
    attempts: int = 1
    warnings: list[str] = field(default_factory=list)
    account: str | None = None
    currency: str | None = None
    account_number: str | None = None
    bic: str | None = None
    issuer: str | None = None
    is_unclear: bool = False
    pending: int = 0


@dataclass
class Document:
    pages: list[DocPage] = field(default_factory=list)

    @property
    def text(self) -> str:
        return "\n\n".join(p.text for p in self.pages if p.text)

    @property
    def tables(self) -> list[SourceTable]:
        return [t for p in self.pages for t in p.tables]
