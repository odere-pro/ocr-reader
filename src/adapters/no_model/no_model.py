from __future__ import annotations

from application.ports import OCRResult, PageImage, RepairContext
from domain.kernel.errors import ModelUnavailable


class NoModelOCR:
    def transcribe(self, page: PageImage, *, model: str, repair_context: RepairContext | None = None) -> OCRResult:
        raise ModelUnavailable("this process has no model server: scans and photos cannot be read")
