"""``ocr_cross_read``'s second reading: a page the model read from its image alone is read again in
zoomed bands, about twice the glyph size of the first reading.

Mixed into ``ExtractStage``. Measured on the real model: the native bitmap of a 150 dpi page misreads ("CIRCLE" for
"CIRKLE") where the upscaled first reading is right, and a second reading at the same scale shares the first's
misreads ("ÄNGSTRÖM" for "ÅNGSTRÖM"). A reading that sees more of each glyph is the independent check.

It is made only where it can decide the status (``input_quality.zoom_skip_reason``). A page whose input
fails ``input_quality`` anyway (below 120 dpi, blurred, faint) is not zoomed: one model call per band saved.

The page's text cells are then voted over its readings (``reading_vote``): the full-page reading, the
zoomed bands and a retry that was not kept. Only while a cell is tied is one more reading made: the native bitmap
(below ``LOW_DPI``, when the first reading was upscaled), then one rescaled reading at ``retry_dpi``. A page whose
readings agree costs no extra call. Every disagreement is kept (``debug/vote-NNN.md``) and fails ``ocr_cross_read``.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from typing import TYPE_CHECKING, Literal

from application.stage_host import StageHost
from domain.errors import ModelCallFailed
from domain.gates import LOW_DPI, band_key, band_readings, band_tables, vote_key
from domain.input_quality import zoom_skip_reason
from domain.reading_vote import same_rows, vote
from domain.report import AgentAction

if TYPE_CHECKING:
    from application.pipeline import _Job
    from application.ports import OCRResult, PageImage, RepairContext
    from domain.document import SourceTable


class ZoomRead(StageHost):
    if TYPE_CHECKING:

        def _ocr_once(
            self, job: _Job, image: PageImage, repair: RepairContext | None = None
        ) -> tuple[OCRResult, list[SourceTable], list[str]]: ...

    def _zoom_read(self, job: _Job, image: PageImage, tables: Sequence[SourceTable] = ()) -> list[SourceTable]:
        """Read the page's zoomed bands (``DocumentReader.render_bands``) and keep them in the job
        (``debug/band-K-NNN.md``) for the gate: all bands, or none when one read fails. Not made (no model call)
        when the page's input fails ``input_quality`` anyway. Returns ``tables`` (the page's reading) with its text
        cells voted over its readings."""
        self._check(job)
        skip = zoom_skip_reason(image.quality)
        if skip is None:
            self._read_bands(job, image)
        else:
            note(job, "ocr_cross_read", f"page {image.number}: check the reading", f"not read: {skip}")
        return self._vote(job, image, list(tables)) if tables else []

    def _read_bands(self, job: _Job, image: PageImage) -> None:
        bands = self.reader.render_bands(job.data, job.filename, image.number)
        readings: list[str] = []
        tokens: list[int] = []
        seconds = 0.0
        outcome = "not read: no bitmap of this page to zoom"
        try:
            for band in bands:
                self._check(job)
                result = self._ocr_once(job, replace(image, image_png=band.image_png, tag=band.tag))[0]
                readings.append(result.markdown)
                tokens.append(result.prompt_tokens)
                seconds += result.seconds
        except ModelCallFailed as exc:
            readings, outcome = [], f"zoomed read failed: {exc}"
        if readings:
            outcome = f"zoomed reading in {len(readings)} band(s), tokens in {tokens}"
        for k, markdown in enumerate(readings):
            job.debug[band_key(image.number, k)] = markdown
        note(job, "ocr_cross_read", f"page {image.number}: check the reading", outcome, round(seconds, 2))

    # ------------------------------------------------------------------ the vote

    def _vote(self, job: _Job, image: PageImage, tables: list[SourceTable]) -> list[SourceTable]:
        n = image.number
        others: dict[str, list[SourceTable]] = {}
        bands = [t for md in band_readings(job.debug, n) for t in band_tables(md, n)]
        if bands:
            others["zoom"] = bands
        retry = job.debug.get(f"debug/retry-{n:03d}.md")
        if retry is not None and not same_rows(retry_tables := band_tables(retry, n), tables):
            others["retry"] = retry_tables  # a retry that was not kept: an independent reading
        result = vote(tables, others)
        for tag in self._tie_breaks(image, retried=retry is not None):
            if not result.tied:
                break
            markdown = self._extra_read(job, image, tag)
            if markdown is not None:
                others[tag] = band_tables(markdown, n)
                result = vote(tables, others)
        if result.disagreements:
            job.debug[vote_key(n)] = "\n".join(result.disagreements) + "\n"
            outcome = f"{len(result.disagreements)} cell(s) differ over {1 + len(others)} reading(s); majority kept"
            note(
                job, "ocr_cross_read", f"page {n}: vote the text cells", outcome + (", tie left" if result.tied else "")
            )
        return result.tables

    def _tie_breaks(self, image: PageImage, *, retried: bool) -> list[Literal["native", "retry"]]:
        """Readings that may break a tie, in order: the native bitmap of an upscaled page below ``LOW_DPI``, then
        one rescaled reading at ``retry_dpi`` (none when the page was already retried: that reading is voting)."""
        q = image.quality
        out: list[Literal["native", "retry"]] = []
        if q.dpi is not None and q.dpi < LOW_DPI and q.upscaled_to:
            out.append("native")
        if not retried:
            out.append("retry")
        return out

    def _extra_read(self, job: _Job, image: PageImage, tag: Literal["native", "retry"]) -> str | None:
        """One more reading of the page (``debug/<tag>-NNN.md``): its native bitmap or its ``retry_dpi`` rendering."""
        self._check(job)
        q, n = image.quality, image.number
        dpi = int(q.dpi) if tag == "native" and q.dpi is not None else self.settings.retry_dpi
        page = self.reader.render_page(job.data, job.filename, n, dpi=dpi)
        reason = f"page {n}: a text cell is tied between readings"
        if page is None or not page.image_png:
            note(job, "ocr_cross_read", reason, f"no {tag} reading: no such rendering of this page")
            return None
        try:
            result = self._ocr_once(job, replace(image, image_png=page.image_png, tag=tag))[0]
        except ModelCallFailed as exc:  # ModelUnavailable is raised: the job cannot go on (as for the bands)
            note(job, "ocr_cross_read", reason, f"{tag} reading failed: {exc}")
            return None
        job.debug[f"debug/{tag}-{n:03d}.md"] = result.markdown
        outcome = f"{tag} reading at {dpi} dpi, tokens in {result.prompt_tokens}"
        note(job, "ocr_cross_read", reason, outcome, round(result.seconds, 2))
        return result.markdown


def note(
    job: _Job, step: Literal["ocr_retry", "ocr_cross_read"], reason: str, outcome: str, seconds: float = 0.0
) -> None:
    action = AgentAction(step=step, model=job.model, reason=reason, outcome=outcome, seconds=seconds)
    job.meta.agent_actions.append(action)
