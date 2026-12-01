"""``ParseStatement`` use case: one file in, common report + CSV + metadata out (docs/adr/0001).

    file → reader (structured formats, PDF text layer; images → the model → table)
         → fingerprint (file kind + header) → recipe store
             hit  → run recipe (no AI)                              ┐
             miss → known header names → recipe (no AI)             ├→ gates → ok | needs_review
                    unknown → the model drafts a recipe, ≤ 2 revisions ┘
         → passing alias/model recipes are saved with a regression sample

Rules decide, the model proposes: every model output (a table or a recipe) is run and checked by code. Nothing that
fails a gate is returned as verified; it comes back as ``needs_review`` with reasons.
"""

from __future__ import annotations

import contextlib
import hashlib
import threading
import time
import traceback
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from application import job_scope
from application.account_runs import file_info, file_quality
from application.attempt import Attempt
from application.cancel_runs import RunCancels, ServiceCancel
from application.inspect import inspect_document
from application.log_reset import LogResetter, ServiceLogReset
from application.model_calls import ModelCallCounter
from application.ports import (
    ArtifactStore,
    BankRegistry,
    CancelToken,
    DocumentReader,
    EventSink,
    InspectResult,
    LanguageModel,
    PageImage,
    PageSlice,
    ParseRequest,
    ParseResult,
    ProgressFn,
    ReadResult,
    RecipeStore,
    RunLookup,
    RunRecorder,
    VisionOCR,
)
from application.provenance import stamp_methods
from application.public_view import without_paths
from application.readiness import ReadinessCheck, ServiceReadiness
from application.runs import cached_result, idempotency_key, job_rows
from application.settings import EngineSettings
from application.stage_export import ExportStage
from application.stage_extract import ExtractStage
from application.stage_transform import TransformStage
from application.validate import accuracy_into, validate_csv_text
from domain.document import DocPage
from domain.errors import (
    ConfigurationError,
    InvalidRequest,
    JobCancelled,
    JobTimeout,
    OcrReaderError,
    StorageFailed,
    classify,
)
from domain.export import standard_csv
from domain.local_model import require_local_model
from domain.report import EnvironmentInfo, InputInfo, ModelsInfo, ProcessMetadata, Quality, StatementReport


def _plain_name(name: str | None) -> str:
    """The last part of a caller's file name. It names a file in the job folder, so never "..", "." or blank."""
    last = (name or "").replace("\\", "/").rsplit("/", 1)[-1]
    return last if last.strip(". ") else "upload"


class _NullEvents:
    def emit(self, event: str, **fields: Any) -> None:
        pass


@dataclass
class _Job:
    request: ParseRequest
    data: bytes
    filename: str
    job_id: str
    run_id: str
    started: float
    deadline: float | None
    cancel: CancelToken | None
    progress: ProgressFn | None
    meta: ProcessMetadata
    model: str
    read: ReadResult | None = None
    pages: list[DocPage] = field(default_factory=list)
    images: dict[int, PageImage] = field(default_factory=dict)
    retried: set[int] = field(default_factory=set)
    debug: dict[str, str] = field(default_factory=dict)
    period: tuple[Any, Any] | None = None
    agent_calls: list[dict[str, Any]] = field(default_factory=list)  # text-model I/O, saved as debug/agent-NN.json


class ParseStatementService(
    ExtractStage, TransformStage, ExportStage, ServiceReadiness, ServiceLogReset, ServiceCancel, ModelCallCounter
):
    def __init__(
        self,
        *,
        reader: DocumentReader,
        store: ArtifactStore,
        banks: BankRegistry,
        recipes: RecipeStore,
        ocr: VisionOCR | None = None,
        llm: LanguageModel | None = None,
        events: EventSink | None = None,
        recorder: RunRecorder | None = None,
        runs: RunLookup | None = None,
        log_reset: LogResetter | None = None,
        cancels: RunCancels | None = None,
        settings: EngineSettings | None = None,
        environment: Callable[[], EnvironmentInfo] | None = None,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
        monotonic: Callable[[], float] = time.monotonic,
        closers: Sequence[Callable[[], None]] = (),
        checks: Sequence[ReadinessCheck] = (),
    ) -> None:
        """``closers`` release what the composition root opened for this service (HTTP pool, run store);
        injected adapters stay the caller's to close."""
        self.reader, self.store, self.banks, self.recipes = reader, store, banks, recipes
        self.ocr, self.llm = ocr, llm
        self.events = events or _NullEvents()
        self.recorder = recorder
        self.runs, self.log_reset, self.cancels = runs, log_reset, cancels
        self.settings = settings or EngineSettings()
        self.environment = environment or (
            lambda: EnvironmentInfo(os="unknown", python="unknown", tool_version=self.settings.tool_version)
        )
        self.now, self.monotonic = now, monotonic
        self._closers, self.checks = list(closers), tuple(checks)
        self._closed = False
        self._close_lock = threading.Lock()

    # ------------------------------------------------------------------ lifecycle

    def close(self) -> None:
        """Release wired resources. Idempotent; ``parse`` raises ``ConfigurationError`` afterwards."""
        with self._close_lock:
            if self._closed:
                return
            self._closed = True
            closers, self._closers = self._closers, []
        for close in closers:
            with contextlib.suppress(Exception):  # close everything even if one fails
                close()

    def __enter__(self) -> ParseStatementService:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    # ------------------------------------------------------------------ inbound port

    def _open(self) -> None:
        if self._closed:
            raise ConfigurationError("ParseStatementService is closed")

    def inspect(self, data: bytes, filename: str) -> InspectResult:
        """Format, size, rule-detected bank and table header; no model calls."""
        self._open()
        return inspect_document(self.reader, self.banks, data, filename)

    def validate_csv(self, csv_text: str, *, default_currency: str | None = None) -> Quality:
        """Deterministic normalisation + gates over standard or bank-header CSV text; no model calls."""
        self._open()
        return validate_csv_text(self.reader, csv_text, default_currency=default_currency)

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        """Full metadata of one run from the run store; None when unknown or no run store is wired."""
        self._open()
        return self.runs.get_run(run_id) if self.runs is not None else None

    def record_run(self, meta: ProcessMetadata) -> bool:
        """Store the metadata of a run another process did; a known run is never replaced."""
        self._open()
        add = getattr(self.recorder, "add_run", None)
        if add is None:
            raise StorageFailed("no run database is wired")
        return add(meta.model_dump(mode="json"))

    def get_job_rows(self, job_id: str, *, offset: int = 0, limit: int = 100) -> PageSlice | None:
        """A page of the transactions in a stored job's report.json; None when the job is unknown."""
        self._open()
        return job_rows(self.store, job_id, offset, limit)

    def parse(
        self, request: ParseRequest, *, progress: ProgressFn | None = None, cancel: CancelToken | None = None
    ) -> ParseResult:
        self._open()
        data, filename, load_error = self._load(request)
        opts = request.options
        model = require_local_model(opts.model or self.settings.model)  # also a name set past validation
        key = idempotency_key(data, opts, tool_version=self.settings.tool_version, model=model)
        trace_id = request.trace_id or uuid.uuid4().hex
        if load_error is None:
            cached = cached_result(self.store, self.events, key, filename, opts, progress, trace_id)
            if cached is not None:
                return cached
        job = _Job(
            request=request,
            data=data,
            filename=filename,
            job_id=key[:16],
            run_id=uuid.uuid4().hex[:16],
            started=self.monotonic(),
            deadline=self.monotonic() + limit if (limit := job_scope.limit(opts.timeout_s)) else None,
            cancel=cancel,
            progress=progress,
            model=model,
            meta=ProcessMetadata(
                job_id=key[:16],
                run_id="",
                idempotency_key=key,
                trace_id=trace_id,
                interface=request.interface,
                created=self.now(),
                input=InputInfo(
                    filename=filename,
                    file_type="unknown",
                    size_bytes=len(data),
                    sha256=hashlib.sha256(data).hexdigest(),
                ),
                models=ModelsInfo(model=model),
                environment=self.environment(),
            ),
        )
        job.meta.run_id = job.run_id
        self._emit(job, "job.started", filename=filename, size=len(data))
        report = StatementReport()
        try:
            if load_error is not None:  # a missing or unreadable path: a bad request, not a crash
                raise load_error
            with job_scope.activate(self._scope(job)):
                self._stage(job, "read", lambda: self._read(job))
                self._stage(job, "extract", lambda: self._extract(job))
                report = self._stage(job, "transform", lambda: self._transform(job))
        except (ConfigurationError, KeyboardInterrupt) as exc:  # wired wrong or stopped: not a document problem
            self._emit(job, "job.aborted", error=type(exc).__name__)
            raise
        except OcrReaderError as exc:
            self._fail(job, exc.code, str(exc))
        except Exception as exc:  # the job boundary: a bug or library failure becomes a typed error, never a crash
            err = classify(exc)
            self._fail(job, err.code, str(err))
            self._emit(job, "job.error", trace=traceback.format_exc())

        csv_text = standard_csv(stamp_methods(report, job.meta.extraction), filename)
        job.meta.timings.total_s = round(self.monotonic() - job.started, 3)
        if job.meta.models.used:
            with contextlib.suppress(Exception):  # e.g. which model server answered, known after the first call
                job.meta.environment = self.environment()
        artifacts = self._export(job, report, csv_text)
        q = job.meta.quality
        self._emit(
            job,
            "job.finished",
            status=job.meta.status,
            error_code=job.meta.error_code,
            rows=q.rows,
            data_verified=q.data_verified,
            straight_through=q.straight_through,
            recipe=job.meta.recipe.id,
            method=job.meta.recipe.method,
            seconds=job.meta.timings.total_s,
        )
        self._progress(job, "done", 1.0)
        return ParseResult(job_id=job.job_id, report=report, metadata=job.meta, csv=csv_text, artifacts=artifacts)

    # ------------------------------------------------------------------ plumbing

    def _load(self, request: ParseRequest) -> tuple[bytes, str, OcrReaderError | None]:
        if request.data is not None:
            return request.data, _plain_name(request.filename), None
        if request.path is None:
            raise ConfigurationError("ParseRequest needs path or data")
        path = Path(request.path)
        try:
            return path.read_bytes(), _plain_name(request.filename or path.name), None
        except OSError as exc:
            return b"", path.name, InvalidRequest(f"cannot read {path.name}: {type(exc).__name__}")

    def _stage(self, job: _Job, name: str, fn: Callable[[], Any]) -> Any:
        self._check(job)
        self._emit(job, "stage.started", stage=name)
        self._progress(job, name, 0.0)
        start = self.monotonic()
        try:
            return fn()
        finally:
            seconds = round(self.monotonic() - start, 3)
            job.meta.timings.stages[name] = seconds
            self._emit(job, "stage.finished", stage=name, seconds=seconds)

    def _emit(self, job: _Job, event: str, **fields: Any) -> None:
        self.events.emit(event, job_id=job.job_id, run_id=job.run_id, trace_id=job.meta.trace_id, **fields)

    def _check(self, job: _Job) -> None:
        if (job.cancel is not None and job.cancel.cancelled) or self._cancel_requested(job.run_id):
            raise JobCancelled("cancelled by caller")
        if job.deadline is not None and self.monotonic() > job.deadline:
            raise JobTimeout(f"job exceeded {job.deadline - job.started:.1f}s")

    def _scope(self, job: _Job) -> job_scope.JobScope:
        deadline = job.deadline
        return job_scope.JobScope(
            check=lambda: self._check(job),
            remaining=lambda: None if deadline is None else deadline - self.monotonic(),
        )

    def _progress(self, job: _Job, stage: str, fraction: float) -> None:
        if job.progress:
            with contextlib.suppress(Exception):  # a broken callback must not break the job
                job.progress(stage, fraction)

    def _fail(self, job: _Job, code: str, message: str) -> None:
        job.meta.status = "failed"
        job.meta.error_code = code
        job.meta.error = without_paths(message)
        self._emit(job, "job.failed", error_code=code, error=message[:500])

    # ------------------------------------------------------------------ quality

    def _quality(self, job: _Job, report: StatementReport, attempt: Attempt) -> None:
        q = file_quality(job.meta.quality, attempt)
        job.meta.normalisation = file_info(attempt)
        q.bank_known = bool(report.bank.name)
        q.straight_through = q.data_verified and q.bank_known
        if job.meta.status != "failed":
            job.meta.status = "ok" if q.data_verified else "needs_review"
        expected = job.request.options.expected_csv_text
        if expected is not None:
            accuracy_into(q, standard_csv(report, job.filename), expected)
