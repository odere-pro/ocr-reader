"""Stages 1-2 of ``ParseStatement``: read the file, then get each page's tables (text layer, or the model reads it).

Mixed into ``ParseStatementService`` by ``pipeline``; ``_check``, ``_progress`` and ``_called`` come from there.
"""

from __future__ import annotations

import itertools
import re
from dataclasses import replace
from decimal import Decimal
from typing import TYPE_CHECKING

from application.model_calls import timed
from application.ports import OCRResult, PageImage, RepairContext
from application.zoom_read import ZoomRead, note
from domain.document import DocPage, SourceTable
from domain.errors import ConfigurationError, ModelCallFailed, ModelUnavailable, OcrReaderError
from domain.input_quality import quality_warnings
from domain.markdown_tables import find_tables
from domain.normalise import Normalised
from domain.report import PageExtraction, execution_summary
from domain.table_checks import validate_page
from domain.values import money

if TYPE_CHECKING:
    from application.pipeline import _Job


# A text layer whose font has a broken ToUnicode CMap: replacement characters, "(cid:N)" glyph ids, private-use code
# points. Above this share of non-space characters the text layer is not used at all.
GARBAGE_MAX = 0.02
_CID_RE = re.compile(r"\(cid:\d+\)")
UNCLEAR = "[UNCLEAR]"


def garbage_ratio(text: str) -> float:
    """Share of non-space characters that are encoding garbage (0.0 for an empty text)."""
    if not text:
        return 0.0
    cid = sum(len(m.group()) for m in _CID_RE.finditer(text))
    rest = _CID_RE.sub("", text)
    bad = cid + sum(ch == "\ufffd" or "\ue000" <= ch <= "\uf8ff" for ch in rest)
    total = sum(not ch.isspace() for ch in text)
    return bad / total if total else 0.0


def _on_page(detail: str, page: int) -> bool:
    return f"(page {page} row " in detail


def _balance_breaks_by_page(n: Normalised) -> dict[int, int]:
    """Balance-chain breaks per page, oldest first like the check itself: a break belongs to the later row."""
    tx = n.transactions
    out: dict[int, int] = {}
    if sum(t.balance is not None for t in tx) < 2:
        return out
    for prev, cur in itertools.pairwise(tx):
        if prev.balance is None or cur.balance is None or prev.balance + cur.amount != cur.balance:
            page = cur.source_page or 0
            out[page] = out.get(page, 0) + 1
    return out


def _page_parse_errors(n: Normalised, page: int) -> int:
    return sum(e.startswith(f"page {page} row ") for e in n.parse_errors)


def page_problems(n: Normalised, page: int) -> int:
    """What a re-read of ``page`` must reduce: its balance breaks, flagged dates and parse errors."""
    dates = sum(_on_page(d, page) for d in n.date_check.details)
    return _balance_breaks_by_page(n).get(page, 0) + dates + _page_parse_errors(n, page)


def _all_problems(n: Normalised) -> int:
    return sum(_balance_breaks_by_page(n).values()) + n.date_check.flagged + len(n.parse_errors)


def repair_context(n: Normalised, page: int) -> RepairContext:
    """What the model is told when it re-reads ``page``: the balance carried in from the row before the page's first
    transaction (or the printed opening balance) and the rows that broke on this page."""
    tx = n.transactions
    first = next((i for i, t in enumerate(tx) if t.source_page == page), None)
    expected: Decimal | None = None
    if first is not None and first > 0:
        expected = tx[first - 1].balance
    elif first == 0:
        expected = n.printed_opening
    details = [d for d in n.balance_check.details if _on_page(d, page)]
    details += [d for d in n.date_check.details if _on_page(d, page)]
    return RepairContext(
        page=page,
        expected_opening_balance=f"{money(expected):f}" if expected is not None else None,
        break_details=tuple(details),
    )


REPAIR_REASON = "balance chain or date check fails"


def repair_verdict(before: Normalised, after: Normalised | None, page: int) -> tuple[bool, str]:
    """Keep a repair re-read only if ``page``'s problems strictly drop, its parse errors don't grow, and the
    document as a whole gets no worse (a page's last balance feeds the next page's first link)."""
    old = page_problems(before, page)
    if after is None:
        return False, f"page problems {old} → recipe does not apply; not kept, first reading stays"
    new = page_problems(after, page)
    kept = (
        new < old
        and _page_parse_errors(after, page) <= _page_parse_errors(before, page)
        and _all_problems(after) <= _all_problems(before)
    )
    return kept, f"page problems {old} → {new}; " + ("kept" if kept else "not kept, first reading stays")


class ExtractStage(ZoomRead):
    # ------------------------------------------------------------------ read and extract

    def _read(self, job: _Job) -> None:
        read = self.reader.read(job.data, job.filename, pages=job.request.options.pages)
        job.read = read
        info = job.meta.input
        info.file_type, info.mime, info.pages = read.file_type, read.mime, read.pages
        info.sheets, info.encoding, info.delimiter = read.sheets, read.encoding, read.delimiter
        job.meta.quality.warnings.extend(read.warnings)
        job.pages = list(read.document.pages)
        for p in job.pages:
            job.meta.extraction.append(
                PageExtraction(
                    page=p.number,
                    method="sheet",
                    tables=len(p.tables),
                    rows=sum(len(t.rows) for t in p.tables),
                    warnings=p.warnings,
                )
            )

    def _extract(self, job: _Job) -> None:
        assert job.read is not None  # noqa: S101  # type narrowing; _read always runs first
        images = job.read.images
        if job.request.options.force_ocr:
            for img in images:
                img.tables = []
        if any(not img.tables for img in images) and self.ocr is None:
            raise ConfigurationError("this file needs OCR but no VisionOCR adapter is configured")
        photo = job.read.file_type == "image"
        for i, image in enumerate(images, start=1):
            self._check(job)
            self._emit(job, "page.started", page=image.number, pages_done=i - 1, pages_total=len(images))
            job.images[image.number] = image
            if photo:
                image.capture = "photo"
            self._drop_garbage_text_layer(job, image)
            if image.tables:  # digital page: columns rebuilt from the text layer, no model needed
                page = DocPage(number=image.number, method="text", text=image.text_layer, tables=image.tables)
                job.debug[f"debug/page-{image.number:03d}.txt"] = image.text_layer
                job.meta.extraction.append(
                    PageExtraction(
                        page=image.number,
                        method="text",
                        tables=len(image.tables),
                        rows=sum(len(t.rows) for t in image.tables),
                    )
                )
            else:
                page = self._ocr_page(job, image)
            job.pages.append(page)
            image.image_png = b""  # page done: drop its bitmap (a later re-read renders the page again)
            job.meta.timings.per_page_s.append(page.seconds)
            self._progress(job, "extract", i / len(images))
        job.meta.models.execution_path, job.meta.models.pages_vlm = execution_summary(job.meta.extraction)
        if (
            images
            and all(not p.tables for p in job.pages)
            and all(any("failed" in w for w in p.warnings) for p in job.pages)
        ):
            raise OcrReaderError("the model could not read any page", code="ocr_failed")

    def _drop_garbage_text_layer(self, job: _Job, image: PageImage) -> None:
        """A corrupt text layer (broken font encoding) is not shown to the model, not used to cross-check its digits,
        and its word-position tables are not trusted: the page is read like a scan."""
        ratio = garbage_ratio(image.text_layer)
        if ratio <= GARBAGE_MAX:
            return
        job.debug[f"debug/page-{image.number:03d}.txt"] = image.text_layer
        job.meta.quality.warnings.append(
            f"page {image.number}: PDF text layer unreadable ({ratio:.0%} encoding garbage), read from the image"
        )
        image.text_layer, image.tables = "", []

    def _repair_read(
        self, job: _Job, image: PageImage, *, text_page: bool, repair: RepairContext
    ) -> tuple[OCRResult, list[SourceTable], list[str]] | None:
        """The one targeted re-read of a page that broke the balance chain or the date check, told what broke."""
        if not text_page:
            return self._reread(job, image, reason=REPAIR_REASON, repair=repair)
        job.retried.add(image.number)  # text-layer page: the model reads the image instead
        try:
            return self._ocr_once(job, image, repair)
        except (ModelCallFailed, ModelUnavailable) as exc:
            note(job, "ocr_retry", f"page {image.number}: {REPAIR_REASON}", f"model read failed: {exc}")
            return None

    def _ocr_page(self, job: _Job, image: PageImage) -> DocPage:
        """The model reads the page; if its table fails the page checks, the page is re-read once at higher DPI."""
        method = "ocr+text_layer" if image.text_layer else "ocr"
        try:
            result, tables, warnings = self._ocr_once(job, image)
        except ModelUnavailable:
            raise
        except ModelCallFailed as exc:
            job.meta.quality.failed_pages += 1
            self._emit(job, "page.failed", page=image.number, error=str(exc)[:300])
            page = DocPage(number=image.number, method=method, model=job.model, warnings=[f"OCR failed: {exc}"])
            job.meta.extraction.append(
                PageExtraction(page=image.number, method=method, model=job.model, warnings=page.warnings)
            )
            return page
        attempts = 1
        if warnings and self.settings.ocr_retries:
            better = self._reread(job, image, reason="; ".join(warnings))
            if better is not None:
                attempts += 1
                if len(better[2]) < len(warnings):
                    result, tables, warnings = better
        if not image.text_layer:  # read from its image alone: a zoomed reading, unless input_quality fails anyway
            tables = self._zoom_read(job, image, tables)
        job.meta.quality.warnings += quality_warnings(image.number, image.quality)  # low_quality_input, tilt
        page = DocPage(
            number=image.number,
            method=method,
            text=result.markdown,
            tables=tables,
            model=result.model,
            seconds=result.seconds,
            attempts=attempts,
            warnings=warnings,
        )
        job.debug[f"debug/page-{image.number:03d}.md"] = result.markdown
        if image.text_layer:
            job.debug[f"debug/page-{image.number:03d}.txt"] = image.text_layer
        job.meta.extraction.append(
            PageExtraction(
                page=image.number,
                method=method,
                model=result.model,
                seconds=page.seconds,
                attempts=attempts,
                tables=len(tables),
                rows=sum(len(t.rows) for t in tables),
                warnings=warnings,
            )
        )
        self._emit(job, "page.ocr", page=image.number, seconds=page.seconds, attempts=attempts, warnings=len(warnings))
        return page

    def _ocr_once(
        self, job: _Job, image: PageImage, repair: RepairContext | None = None
    ) -> tuple[OCRResult, list[SourceTable], list[str]]:
        assert self.ocr is not None  # noqa: S101  # type narrowing; checked by the caller
        page = image if image.image_png else self._render(job, image)
        if repair is not None or image.tag != "page":
            self._emit(job, "page.reread", page=image.number, reading=image.tag)
        with timed("vision", job.model, self._called(job), image.number) as usage:
            if repair is None:
                result = self.ocr.transcribe(page, model=job.model)
            else:
                result = self.ocr.transcribe(page, model=job.model, repair_context=repair)
            usage.model = result.model
            usage.tokens(getattr(result, "prompt_tokens", 0), getattr(result, "completion_tokens", 0))
        job.meta.models.add_prompt_hash(getattr(result, "prompt_hash", None))
        found = find_tables(result.markdown)
        warnings = validate_page(found, image.text_layer or None)
        if result.truncated:
            warnings.append("model output hit the token limit")
        unclear = sum(UNCLEAR in cell for t in found for row in t.rows for cell in row)
        if unclear:
            warnings.append(f"{unclear} cell(s) marked {UNCLEAR} (illegible) in model output")
        if not found and sum(ch.isdigit() for ch in result.markdown) > 40:
            warnings.append("no table found in model output")
        tables = [
            SourceTable(page=image.number, index=t.index, header=t.header, rows=t.rows, caption=t.caption)
            for t in found
        ]
        return result, tables, warnings

    def _render(self, job: _Job, image: PageImage) -> PageImage:
        """Rasterise a PDF page only now that the model must read it; the bitmap is not kept on ``image``."""
        rendered = self.reader.render_page(job.data, job.filename, image.number)
        if rendered is None or not rendered.image_png:
            raise ModelCallFailed(f"page {image.number}: no image to read")
        image.quality = rendered.quality  # the page's input quality, kept on the job
        return replace(image, image_png=rendered.image_png)

    def _reread(
        self, job: _Job, image: PageImage, reason: str, repair: RepairContext | None = None
    ) -> tuple[OCRResult, list[SourceTable], list[str]] | None:
        """The one retry: the same model reads the page re-rendered at retry_dpi (a PDF page; a photo is decoded again).
        ``repair``: a balance-break re-read, told what broke on this page."""
        if image.number in job.retried:
            return None
        job.retried.add(image.number)
        hi = self.reader.render_page(job.data, job.filename, image.number, dpi=self.settings.retry_dpi)
        if hi is None and repair is not None:
            # A photo has no sharper bitmap, but a repair re-read is told what broke, so it still adds information.
            hi = self.reader.render_page(job.data, job.filename, image.number, dpi=None)
        if hi is None:
            note(
                job,
                "ocr_retry",
                f"page {image.number}: {reason}",
                "not retried: no sharper rendering of this page exists",
            )
            return None
        start = self.monotonic()
        try:
            # The job's view of the page (a corrupt text layer already dropped), the sharper bitmap.
            attempt = self._ocr_once(job, replace(image, image_png=hi.image_png, tag="retry"), repair)
        except (ModelCallFailed, ModelUnavailable) as exc:
            seconds = round(self.monotonic() - start, 2)
            note(job, "ocr_retry", f"page {image.number}: {reason}", f"re-read failed: {exc}", seconds)
            return None
        job.debug[f"debug/retry-{image.number:03d}.md"] = attempt[0].markdown
        outcome = f"re-read at {self.settings.retry_dpi} dpi: {len(attempt[2])} warning(s)"
        note(job, "ocr_retry", f"page {image.number}: {reason}", outcome, attempt[0].seconds)
        return attempt
