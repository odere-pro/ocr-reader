from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from typing import TYPE_CHECKING, Literal

from application.pipeline.extract.stage_host import StageHost
from domain.checks.gates import zoom_skip_reason
from domain.kernel.errors import ModelCallFailed
from domain.kernel.report import AgentAction
from domain.tables.document import band_key, band_readings, band_tables, same_rows, vote, vote_key

if TYPE_CHECKING:
    from application.pipeline import _Job
    from application.ports import OCRResult, PageImage, RepairContext
    from domain.tables.document import SourceTable


class ZoomRead(StageHost):
    if TYPE_CHECKING:

        def _ocr_once(
            self, job: _Job, image: PageImage, repair: RepairContext | None = None
        ) -> tuple[OCRResult, list[SourceTable], list[str]]: ...

    def _zoom_read(self, job: _Job, image: PageImage, tables: Sequence[SourceTable] = ()) -> list[SourceTable]:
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

    def _vote(self, job: _Job, image: PageImage, tables: list[SourceTable]) -> list[SourceTable]:
        n = image.number
        others: dict[str, list[SourceTable]] = {}
        bands = [t for md in band_readings(job.debug, n) for t in band_tables(md, n)]
        if bands:
            others["zoom"] = bands
        retry = job.debug.get(f"debug/retry-{n:03d}.md")
        if retry is not None and not same_rows(retry_tables := band_tables(retry, n), tables):
            others["retry"] = retry_tables
        result = vote(tables, others)
        if result.disagreements:
            job.debug[vote_key(n)] = "\n".join(result.disagreements) + "\n"
            outcome = f"{len(result.disagreements)} cell(s) differ over {1 + len(others)} reading(s); page kept"
            note(job, "ocr_cross_read", f"page {n}: compare the text cells", outcome)
        return result.tables


def note(
    job: _Job, step: Literal["ocr_retry", "ocr_cross_read"], reason: str, outcome: str, seconds: float = 0.0
) -> None:
    action = AgentAction(step=step, model=job.model, reason=reason, outcome=outcome, seconds=seconds)
    job.meta.agent_actions.append(action)
