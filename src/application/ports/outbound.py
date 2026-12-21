from __future__ import annotations

from collections.abc import Collection, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

from application.ports.inbound import LogReset, Scope
from domain.checks.gates import PageQuality
from domain.statement.banks import BankRule
from domain.statement.recipe import Recipe, RecipeSample
from domain.tables.document import Document, SourceTable


@dataclass
class PageImage:
    number: int
    image_png: bytes
    text_layer: str = ""
    tables: list[SourceTable] = field(default_factory=list)
    capture: Literal["scan", "photo"] = "scan"
    quality: PageQuality = field(default_factory=PageQuality)
    tag: str = "page"


@dataclass
class ReadResult:
    file_type: str
    mime: str | None
    document: Document = field(default_factory=Document)
    images: list[PageImage] = field(default_factory=list)
    pages: int | None = None
    sheets: list[str] = field(default_factory=list)
    encoding: str | None = None
    delimiter: str | None = None
    warnings: list[str] = field(default_factory=list)


class DocumentReader(Protocol):
    def read(self, data: bytes, filename: str, *, pages: str | None = None, preview: bool = False) -> ReadResult: ...


class PageRenderer(Protocol):
    def render_page(self, data: bytes, filename: str, page: int, *, dpi: int | None = None) -> PageImage | None: ...

    def render_bands(self, data: bytes, filename: str, page: int) -> list[PageImage]: ...


class DocumentSource(DocumentReader, PageRenderer, Protocol): ...


@dataclass
class OCRResult:
    markdown: str
    model: str
    seconds: float
    truncated: bool = False
    prompt_tokens: int = 0
    completion_tokens: int = 0
    prompt_hash: str | None = None


@dataclass(frozen=True)
class RepairContext:
    page: int
    expected_opening_balance: str | None = None
    break_details: tuple[str, ...] = ()


class VisionOCR(Protocol):
    def transcribe(self, page: PageImage, *, model: str, repair_context: RepairContext | None = None) -> OCRResult: ...


class LanguageModel(Protocol):
    def complete_json(self, *, model: str, system: str, prompt: str, schema: dict[str, Any]) -> dict[str, Any]: ...


class ArtifactReader(Protocol):
    def find_job(self, idempotency_key: str) -> str | None: ...

    def load_text(self, job_id: str, name: str) -> tuple[str, str] | None: ...


class ArtifactWriter(Protocol):
    def save_bytes(self, job_id: str, name: str, data: bytes) -> str: ...

    def save_text(self, job_id: str, name: str, text: str) -> str: ...


class RunArchive(Protocol):
    def discard(self, job_id: str, folders: Sequence[str], *, keep: Collection[str]) -> None: ...

    def append_run(self, record: dict[str, Any]) -> None: ...


class ArtifactStore(ArtifactReader, ArtifactWriter, RunArchive, Protocol): ...


class RecipeLookup(Protocol):
    def find(self, kind: str, header: list[str], text: str) -> Recipe | None: ...


class RecipeSave(Protocol):
    def save(self, recipe: Recipe, sample: RecipeSample | None) -> str: ...


class RecipeCatalog(Protocol):
    def get(self, recipe_id: str) -> tuple[Recipe, RecipeSample | None, str] | None: ...

    def list(self) -> list[tuple[Recipe, RecipeSample | None, str]]: ...


class RecipeStore(RecipeLookup, RecipeSave, RecipeCatalog, Protocol): ...


class BankRegistry(Protocol):
    def rules(self) -> list[BankRule]: ...

    def get(self, name: str) -> BankRule | None: ...


class RunRecorder(Protocol):
    def record_run(self, meta: dict[str, Any]) -> None: ...

    def add_run(self, meta: dict[str, Any]) -> bool: ...


class RunLookup(Protocol):
    def get_run(self, run_id: str) -> dict[str, Any] | None: ...


class ReadinessCheck(Protocol):
    name: str

    def check(self) -> str: ...


class EventSink(Protocol):
    def emit(self, event: str, **fields: Any) -> None: ...


class RunCancels(Protocol):
    def active(self) -> list[dict[str, Any]]: ...

    def request(self, run_id: str) -> bool: ...


class CancelRequested(Protocol):
    def requested(self, run_id: str) -> bool: ...


class RunCancelStore(RunCancels, CancelRequested, Protocol): ...


class LogResetter(Protocol):
    def reset(self, scope: Scope) -> LogReset: ...
