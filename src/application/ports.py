"""Ports. Inbound: ``ParseStatement``, ``InspectStatement``, ``ValidateStatement``, ``GetRunMetadata``,
``CheckReadiness``. Outbound: everything the use case needs from the outside world.

The host app depends on ``ParseRequest``/``ParseResult`` (+ the report models in ``domain.report``) only.
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field

from domain.banks import BankRule
from domain.document import Document, SourceTable
from domain.gates import PageQuality
from domain.local_model import LocalModelName
from domain.recipe import Recipe, RecipeSample
from domain.report import BankInfo, ProcessMetadata, Quality, StatementReport, Transaction

# --------------------------------------------------------------------------- inbound


class ParseOptions(BaseModel):
    model_config = ConfigDict(extra="forbid")

    model: LocalModelName | None = None  # None = configured default (one model for images and text)
    dialects: list[str] = Field(default_factory=list, description="Extra CSV layouts, e.g. ['handelsbanken'].")
    wide: bool = Field(default=False, description="Also write parsed_wide.csv with extra columns as real columns.")
    expected_csv_text: str | None = Field(
        default=None, description="Ground-truth CSV text in the standard schema → real accuracy (never a file path)."
    )
    pages: str | None = Field(default=None, description='PDF pages to read, e.g. "1-3".')
    day_first: bool = True
    default_currency: str | None = None
    use_agents: bool = Field(default=True, description="False = never call the text model (rules only).")
    learn_recipes: bool = True
    timeout_s: float | None = Field(default=None, description="Whole-job time limit.")
    keep_debug: bool = True
    force_ocr: bool = Field(default=False, description="Read digital PDF pages with the vision model too (benchmarks).")
    use_cache: bool = Field(
        default=False, description="Return the stored result of an earlier successful run of the same file and options."
    )


class ParseRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", arbitrary_types_allowed=True)

    path: Path | None = None
    data: bytes | None = None
    filename: str | None = None
    options: ParseOptions = Field(default_factory=ParseOptions)
    # Caller context: written to the run metadata, never part of the idempotency key.
    interface: str | None = Field(
        default=None,
        pattern=r"^[a-z][a-z0-9_-]{0,31}$",
        description="Entry point that drove the run: cli, api, mcp, ...",
    )
    trace_id: str | None = Field(
        default=None,
        max_length=256,
        pattern=r"^[\x21-\x7e]+$",
        description="Caller's trace id (X-Request-ID, traceparent) for correlating logs across services.",
    )


@dataclass
class ParseResult:
    job_id: str
    report: StatementReport
    metadata: ProcessMetadata
    csv: str  # standard-schema CSV text
    artifacts: dict[str, str] = field(default_factory=dict)  # name → location (path/URI) from the ArtifactStore

    @property
    def ok(self) -> bool:
        return self.metadata.status != "failed"


class CancelToken:
    """Thread-safe: ``cancel()`` may be called from a disconnect callback or a timer thread."""

    def __init__(self) -> None:
        self._event = threading.Event()

    @property
    def cancelled(self) -> bool:
        return self._event.is_set()

    def cancel(self) -> None:
        self._event.set()


ProgressFn = Callable[[str, float], None]  # (stage, fraction 0..1)


@runtime_checkable
class ParseStatement(Protocol):
    def parse(
        self, request: ParseRequest, *, progress: ProgressFn | None = None, cancel: CancelToken | None = None
    ) -> ParseResult: ...


class InspectResult(BaseModel):
    """What a file is, before any parsing: format, size, rule-detected bank and the transaction table's header."""

    model_config = ConfigDict(extra="forbid")

    filename: str
    file_type: str
    mime: str | None = None
    size_bytes: int
    sha256: str
    encoding: str | None = None
    delimiter: str | None = None
    pages: int | None = None
    sheets: list[str] = Field(default_factory=list)
    bank: BankInfo = Field(default_factory=BankInfo)
    header: list[str] = Field(default_factory=list, description="Header of the main transaction table; [] if none.")
    tables: int = Field(default=0, description="Tables found without a model (sheets, CSV, PDF text layer).")
    data_rows: int = Field(default=0, description="Rows in the main transaction table layout.")
    needs_ocr_pages: list[int] = Field(default_factory=list, description="Pages that only a vision model can read.")
    warnings: list[str] = Field(default_factory=list)


@runtime_checkable
class InspectStatement(Protocol):
    def inspect(self, data: bytes, filename: str) -> InspectResult:
        """Read and classify a file with no model calls. Raises the reader's typed errors (empty, too large, ...)."""
        ...


@runtime_checkable
class ValidateStatement(Protocol):
    def validate_csv(self, csv_text: str, *, default_currency: str | None = None) -> Quality:
        """Deterministic normalisation + gates (balance chain, dates) over standard or bank-header CSV text."""
        ...


@dataclass
class PageSlice:
    job_id: str
    offset: int
    limit: int
    total: int
    items: list[Transaction]


@runtime_checkable
class GetRunMetadata(Protocol):
    def get_run(self, run_id: str) -> dict[str, Any] | None:
        """Full run metadata (incl. ``agent_actions``) as JSON-able data, or None if unknown."""
        ...

    def get_job_rows(self, job_id: str, *, offset: int = 0, limit: int = 100) -> PageSlice | None:
        """A page of a stored job's transactions, or None if the job is unknown."""


@runtime_checkable
class RecordRun(Protocol):
    # The metadata of a run another process did. False when that run is known already.
    def record_run(self, meta: ProcessMetadata) -> bool: ...


class CheckResult(BaseModel):
    name: str
    ok: bool
    detail: str = ""
    seconds: float = 0.0


class Readiness(BaseModel):
    """Per-check results of a readiness probe; ``ready`` only when every check passed."""

    ready: bool
    checks: list[CheckResult] = Field(default_factory=list)

    @property
    def failing(self) -> list[str]:
        return [c.name for c in self.checks if not c.ok]


@runtime_checkable
class CheckReadiness(Protocol):
    def ready(self) -> Readiness:
        """Run every readiness check (run DB, model server) with short timeouts; never raises."""
        ...


# --------------------------------------------------------------------------- outbound


@dataclass
class PageImage:
    number: int
    image_png: bytes  # empty = not rendered yet (PDF pages): ``DocumentReader.render_page`` makes it on demand
    text_layer: str = ""  # empty for scanned pages / images
    tables: list[SourceTable] = field(default_factory=list)  # from the text layer's word positions (no model)
    capture: Literal["scan", "photo"] = "scan"  # photo = camera image (picks the camera prompt)
    quality: PageQuality = field(default_factory=PageQuality)  # measured on the source once the bitmap exists
    tag: str = "page"  # which rendering the model reads: page, retry or band-K (debug/<tag>-NNN.md, replay)


@dataclass
class ReadResult:
    file_type: str
    mime: str | None
    document: Document = field(default_factory=Document)  # pages that need no model (sheets, CSV, TXT)
    images: list[PageImage] = field(default_factory=list)  # PDF pages (not rendered) and images (PNG)
    pages: int | None = None
    sheets: list[str] = field(default_factory=list)
    encoding: str | None = None
    delimiter: str | None = None
    warnings: list[str] = field(default_factory=list)


class DocumentReader(Protocol):
    # ``preview=True``: the light read of ``inspect`` (< 25 ms): fast PDF text layers, images not decoded (no PNG).
    def read(self, data: bytes, filename: str, *, pages: str | None = None, preview: bool = False) -> ReadResult: ...

    # One page at the read resolution (``dpi=None``) or at ``dpi`` (OCR retry); None if not possible.
    def render_page(self, data: bytes, filename: str, page: int, *, dpi: int | None = None) -> PageImage | None: ...

    # The zoomed reading: overlapping horizontal bands, each enlarged to the pixel budget; [] if not possible.
    def render_bands(self, data: bytes, filename: str, page: int) -> list[PageImage]: ...


@dataclass
class OCRResult:
    markdown: str
    model: str
    seconds: float
    truncated: bool = False
    prompt_tokens: int = 0  # 0 = not reported by the model server
    completion_tokens: int = 0
    prompt_hash: str | None = None  # sha256[:16] of the prompt templates used (None: adapter has none, e.g. replay)


@dataclass(frozen=True)
class RepairContext:
    """A targeted re-read of a page that broke the balance chain: what the model should check.

    The adapter must read the image only (never the text layer, which may be the very thing that is wrong)."""

    page: int
    expected_opening_balance: str | None = None  # balance before the page's first transaction, if known
    break_details: tuple[str, ...] = ()  # the rows that failed the balance chain / date check on this page


class VisionOCR(Protocol):
    def transcribe(self, page: PageImage, *, model: str, repair_context: RepairContext | None = None) -> OCRResult: ...


class LanguageModel(Protocol):
    def complete_json(self, *, model: str, system: str, prompt: str, schema: dict[str, Any]) -> dict[str, Any]: ...


class ArtifactStore(Protocol):
    def find_job(self, idempotency_key: str) -> str | None: ...

    def save_bytes(self, job_id: str, name: str, data: bytes) -> str: ...

    def save_text(self, job_id: str, name: str, text: str) -> str: ...

    def load_text(self, job_id: str, name: str) -> tuple[str, str] | None:
        """(text, location) of a stored artifact, or None. Optional: without it ``use_cache`` always parses."""

    def discard(self, job_id: str, folders: Sequence[str], *, keep: Collection[str]) -> None:
        """Delete artifacts under ``folders`` not named in ``keep``. Optional: without it an earlier run's stay."""

    def append_run(self, record: dict[str, Any]) -> None: ...


class RecipeStore(Protocol):
    def find(self, kind: str, header: list[str], text: str) -> Recipe | None: ...

    def get(self, recipe_id: str) -> tuple[Recipe, RecipeSample | None, str] | None: ...

    def list(self) -> list[tuple[Recipe, RecipeSample | None, str]]: ...

    def save(self, recipe: Recipe, sample: RecipeSample | None) -> str: ...


class BankRegistry(Protocol):
    def rules(self) -> list[BankRule]: ...

    def get(self, name: str) -> BankRule | None: ...


class RunRecorder(Protocol):
    """Analytics sink for finished runs (JSON-able dicts). Optional ``add_run(meta) -> bool``: False when known."""

    def record_run(self, meta: dict[str, Any]) -> None: ...


class RunLookup(Protocol):
    """Read side of the run store: one run's metadata by ``run_id``."""

    def get_run(self, run_id: str) -> dict[str, Any] | None: ...


class ReadinessCheck(Protocol):
    """One dependency the service needs to take work (run DB, model server)."""

    name: str

    def check(self) -> str:
        """A short detail when ready; raise when not. Must finish within a few seconds."""
        ...


class EventSink(Protocol):
    def emit(self, event: str, **fields: Any) -> None: ...


__all__ = [
    "ArtifactStore",
    "BankInfo",
    "BankRegistry",
    "BankRule",
    "CancelToken",
    "CheckReadiness",
    "CheckResult",
    "DocumentReader",
    "EventSink",
    "GetRunMetadata",
    "InspectResult",
    "InspectStatement",
    "LanguageModel",
    "OCRResult",
    "PageImage",
    "PageSlice",
    "ParseOptions",
    "ParseRequest",
    "ParseResult",
    "ParseStatement",
    "ReadResult",
    "Readiness",
    "ReadinessCheck",
    "RecipeStore",
    "RecordRun",
    "RepairContext",
    "RunLookup",
    "RunRecorder",
    "ValidateStatement",
    "VisionOCR",
]
