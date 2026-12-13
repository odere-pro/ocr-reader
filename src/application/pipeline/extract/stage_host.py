from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from application.model_calls import OnCall
    from application.pipeline import _Job
    from application.pipeline.transform.attempt import Attempt
    from application.ports import (
        ArtifactStore,
        BankRegistry,
        DocumentReader,
        EventSink,
        LanguageModel,
        OCRResult,
        PageImage,
        RecipeStore,
        RepairContext,
        RunRecorder,
        VisionOCR,
    )
    from application.ports.settings import EngineSettings
    from application.runs.job_scope import JobScope
    from domain.document import SourceTable
    from domain.report import StatementReport


class StageHost:
    if TYPE_CHECKING:
        reader: DocumentReader
        store: ArtifactStore
        banks: BankRegistry
        recipes: RecipeStore
        ocr: VisionOCR | None
        llm: LanguageModel | None
        events: EventSink
        recorder: RunRecorder | None
        settings: EngineSettings
        monotonic: Callable[[], float]

        def _emit(self, job: _Job, event: str, **fields: Any) -> None: ...
        def _fail(self, job: _Job, code: str, message: str) -> None: ...
        def _check(self, job: _Job) -> None: ...
        def _scope(self, job: _Job) -> JobScope: ...
        def _progress(self, job: _Job, stage: str, fraction: float) -> None: ...
        def _called(self, job: _Job) -> OnCall: ...
        def _quality(self, job: _Job, report: StatementReport, attempt: Attempt) -> None: ...
        def _repair_read(
            self, job: _Job, image: PageImage, *, text_page: bool, repair: RepairContext
        ) -> tuple[OCRResult, list[SourceTable], list[str]] | None: ...
