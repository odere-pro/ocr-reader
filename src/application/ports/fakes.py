from __future__ import annotations

import re
from collections.abc import Collection, Iterator, Sequence
from contextlib import AbstractContextManager, contextmanager
from datetime import UTC, datetime, timedelta
from typing import Any

from application.ports.inbound import (
    CancelToken,
    InspectResult,
    LogReset,
    PageSlice,
    ParseOptions,
    ParseRequest,
    ParseResult,
    ProgressFn,
    Readiness,
    Scope,
)
from application.ports.outbound import OCRResult, PageImage, ReadResult, RepairContext
from domain.kernel.errors import Code, InvalidRequest, MappingFailed, StorageFailed
from domain.kernel.report import EnvironmentInfo, InputInfo, ProcessMetadata, Quality, StatementReport, Transaction
from domain.statement.banks import BankRule
from domain.statement.recipe import Recipe, RecipeSample, matches

START = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)
PRIVATE_CODES = (Code.INTERNAL, Code.STORAGE_ERROR, Code.UNTRUSTED_SERVER)
JOB_ID = re.compile(r"[0-9a-f]{16}")


class FixedClock:
    def __init__(self, start: datetime = START, *, step: float = 0.0) -> None:
        if start.utcoffset() is None:
            raise ValueError("naive_start")
        if step < 0:
            raise ValueError("negative_step")
        self._start, self._step, self._elapsed_s = start.astimezone(UTC), step, 0.0

    def now(self) -> datetime:
        return self._start + timedelta(seconds=self._elapsed_s)

    def monotonic(self) -> float:
        self.advance(self._step)
        return self._elapsed_s

    def advance(self, seconds: float) -> None:
        if seconds < 0:
            raise ValueError("negative_step")
        self._elapsed_s += seconds


def failed_metadata(filename: str, code: str) -> ProcessMetadata:
    return ProcessMetadata(
        job_id="0" * 16,
        run_id="fake",
        idempotency_key="0" * 64,
        created=START,
        input=InputInfo(filename=filename, file_type="unknown", size_bytes=0, sha256="0" * 64),
        environment=EnvironmentInfo(os="fake", python="fake", tool_version="fake"),
        status="failed",
        error_code=code,
    )


class FakeStatementService:
    def __init__(self) -> None:
        self.recorded: list[ProcessMetadata] = []

    def parse(
        self, request: ParseRequest, *, progress: ProgressFn | None = None, cancel: CancelToken | None = None
    ) -> ParseResult:
        meta = failed_metadata(request.filename or "statement", Code.EMPTY_FILE)
        return ParseResult(job_id=meta.job_id, report=StatementReport(), metadata=meta, csv="")

    def inspect(self, data: bytes, filename: str) -> InspectResult:
        suffix = filename.rsplit(".", 1)[-1].lower()
        return InspectResult(filename=filename, file_type=suffix, size_bytes=len(data), sha256="0" * 64)

    def validate_csv(self, csv_text: str, *, default_currency: str | None = None) -> Quality:
        if "booking_date" not in csv_text.partition("\n")[0]:
            raise MappingFailed("CSV columns are neither the standard schema nor known bank column names")
        return Quality()

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        return None

    def get_job_rows(self, job_id: str, *, offset: int = 0, limit: int = 100) -> PageSlice | None:
        if not JOB_ID.fullmatch(job_id):
            raise InvalidRequest("job_id must be 16 lowercase hex characters")
        return None

    def record_run(self, meta: ProcessMetadata) -> bool:
        raise StorageFailed("no run database is wired")

    def ready(self) -> Readiness:
        return Readiness(ready=True)

    def active_runs(self) -> list[dict[str, Any]]:
        raise StorageFailed("no run database is wired")

    def cancel_run(self, run_id: str) -> bool:
        raise StorageFailed("no run database is wired")

    def reset_logs(self, scope: str) -> LogReset:
        if scope not in ("events", "all"):
            raise InvalidRequest("scope must be one of events, all")
        raise StorageFailed("no run database is wired")


class FakeSurfaceViews:
    def public_error(self, code: str | None, message: str | None) -> str:
        return message if message and code not in PRIVATE_CODES else "The run failed."

    def public_metadata(self, meta: Any) -> Any:
        return meta

    def transactions_csv(self, transactions: Sequence[Transaction]) -> str:
        return "transaction_id,booking_date\n"

    def checked_currency(self, currency: str | None) -> str | None:
        if currency is not None and not re.fullmatch(r"[A-Z]{3}", currency):
            raise InvalidRequest("default_currency must be a three-letter upper-case code, e.g. SEK")
        return currency

    def checked_options(self, **given: Any) -> ParseOptions:
        return ParseOptions(**{k: v for k, v in given.items() if v is not None})

    def untrusted_label(self, text: str) -> str:
        return text[:48]

    def default_limit(self, seconds: float) -> AbstractContextManager[None]:
        return _no_limit()


@contextmanager
def _no_limit() -> Iterator[None]:
    yield


class FakeDocumentSource:
    def read(self, data: bytes, filename: str, *, pages: str | None = None, preview: bool = False) -> ReadResult:
        return ReadResult(file_type=filename.rsplit(".", 1)[-1].lower(), mime=None)

    def render_page(self, data: bytes, filename: str, page: int, *, dpi: int | None = None) -> PageImage | None:
        return PageImage(number=page, image_png=b"png") if filename.endswith(".pdf") else None

    def render_bands(self, data: bytes, filename: str, page: int) -> list[PageImage]:
        return []


class FakeVisionOCR:
    def __init__(self, markdown: str) -> None:
        self.markdown = markdown

    def transcribe(self, page: PageImage, *, model: str, repair_context: RepairContext | None = None) -> OCRResult:
        return OCRResult(markdown=self.markdown, model=model, seconds=0.0)


class FakeLanguageModel:
    def __init__(self, answers: list[dict[str, Any]]) -> None:
        self.answers = list(answers)

    def complete_json(self, *, model: str, system: str, prompt: str, schema: dict[str, Any]) -> dict[str, Any]:
        return self.answers.pop(0)


class FakeArtifactStore:
    def __init__(self) -> None:
        self.files: dict[str, bytes] = {}
        self.runs: list[dict[str, Any]] = []

    def find_job(self, idempotency_key: str) -> str | None:
        job_id = idempotency_key[:16]
        return job_id if f"{job_id}/metadata.json" in self.files else None

    def load_text(self, job_id: str, name: str) -> tuple[str, str] | None:
        key = f"{job_id}/{name}"
        return (self.files[key].decode("utf-8"), f"fake://{key}") if key in self.files else None

    def save_bytes(self, job_id: str, name: str, data: bytes) -> str:
        self.files[f"{job_id}/{name}"] = data
        return f"fake://{job_id}/{name}"

    def save_text(self, job_id: str, name: str, text: str) -> str:
        return self.save_bytes(job_id, name, text.encode("utf-8"))

    def discard(self, job_id: str, folders: Sequence[str], *, keep: Collection[str]) -> None:
        prefixes = tuple(f"{job_id}/{folder}/" for folder in folders)
        wanted = {f"{job_id}/{name}" for name in keep}
        self.files = {k: v for k, v in self.files.items() if k in wanted or not k.startswith(prefixes)}

    def append_run(self, record: dict[str, Any]) -> None:
        self.runs.append(record)


class FakeRecipeStore:
    def __init__(self) -> None:
        self.saved: dict[str, tuple[Recipe, RecipeSample | None]] = {}

    def find(self, kind: str, header: list[str], text: str) -> Recipe | None:
        return next((r for r, _ in self.saved.values() if matches(r, kind, header, text)), None)

    def save(self, recipe: Recipe, sample: RecipeSample | None) -> str:
        self.saved[recipe.id] = (recipe, sample)
        return f"fake://{recipe.id}"

    def get(self, recipe_id: str) -> tuple[Recipe, RecipeSample | None, str] | None:
        found = self.saved.get(recipe_id)
        return (found[0], found[1], f"fake://{recipe_id}") if found else None

    def list(self) -> list[tuple[Recipe, RecipeSample | None, str]]:
        return [(r, s, f"fake://{r.id}") for r, s in sorted(self.saved.values(), key=lambda x: x[0].id)]


class FakeBankRegistry:
    def __init__(self, rules: Sequence[BankRule] = ()) -> None:
        self._rules = list(rules)

    def rules(self) -> list[BankRule]:
        return list(self._rules)

    def get(self, name: str) -> BankRule | None:
        return next((r for r in self._rules if r.name == name), None)


class FakeRunLog:
    def __init__(self) -> None:
        self.runs: dict[str, dict[str, Any]] = {}
        self.cancels: set[str] = set()

    def record_run(self, meta: dict[str, Any]) -> None:
        self.runs[meta["run_id"]] = meta

    def add_run(self, meta: dict[str, Any]) -> bool:
        if meta["run_id"] in self.runs:
            return False
        self.runs[meta["run_id"]] = meta
        return True

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        return self.runs.get(run_id)

    def active(self) -> list[dict[str, Any]]:
        return []

    def request(self, run_id: str) -> bool:
        return False

    def requested(self, run_id: str) -> bool:
        return run_id in self.cancels

    def reset(self, scope: Scope) -> LogReset:
        count = len(self.runs) if scope == "all" else 0
        self.runs = {} if scope == "all" else self.runs
        return LogReset(scope=scope, events=0, runs=count)


class FakeReadinessCheck:
    def __init__(self, name: str = "fake", detail: str = "ok") -> None:
        self.name, self.detail = name, detail

    def check(self) -> str:
        return self.detail


class FakeEventSink:
    def __init__(self) -> None:
        self.events: list[tuple[str, dict[str, Any]]] = []

    def emit(self, event: str, **fields: Any) -> None:
        self.events.append((event, fields))


FAKES: dict[str, type] = {
    "Clock": FixedClock,
    "ParseStatement": FakeStatementService,
    "InspectStatement": FakeStatementService,
    "ValidateStatement": FakeStatementService,
    "GetRunMetadata": FakeStatementService,
    "RecordRun": FakeStatementService,
    "CheckReadiness": FakeStatementService,
    "CancelRuns": FakeStatementService,
    "ResetLogs": FakeStatementService,
    "PublicRunView": FakeSurfaceViews,
    "ValidateAccounts": FakeSurfaceViews,
    "SurfaceInput": FakeSurfaceViews,
    "RunDeadline": FakeSurfaceViews,
    "DocumentReader": FakeDocumentSource,
    "PageRenderer": FakeDocumentSource,
    "DocumentSource": FakeDocumentSource,
    "VisionOCR": FakeVisionOCR,
    "LanguageModel": FakeLanguageModel,
    "ArtifactReader": FakeArtifactStore,
    "ArtifactWriter": FakeArtifactStore,
    "RunArchive": FakeArtifactStore,
    "ArtifactStore": FakeArtifactStore,
    "RecipeLookup": FakeRecipeStore,
    "RecipeSave": FakeRecipeStore,
    "RecipeCatalog": FakeRecipeStore,
    "RecipeStore": FakeRecipeStore,
    "BankRegistry": FakeBankRegistry,
    "RunRecorder": FakeRunLog,
    "RunLookup": FakeRunLog,
    "RunCancels": FakeRunLog,
    "CancelRequested": FakeRunLog,
    "RunCancelStore": FakeRunLog,
    "LogResetter": FakeRunLog,
    "ReadinessCheck": FakeReadinessCheck,
    "EventSink": FakeEventSink,
}
