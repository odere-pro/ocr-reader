from __future__ import annotations

import threading
from collections.abc import Callable, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field

from domain.kernel.errors import LocalModelName
from domain.kernel.report import BankInfo, ProcessMetadata, Quality, StatementReport, Transaction


class ParseOptions(BaseModel):
    model_config = ConfigDict(extra="forbid")

    model: LocalModelName | None = None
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
    interface: str | None = Field(
        default=None,
        pattern=r"^[a-z][a-z0-9_-]{0,31}$",
        description="Entry point of the run: cli, api, mcp. The run metadata keeps it. The idempotency key does not.",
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
    csv: str
    artifacts: dict[str, str] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return self.metadata.status != "failed"


class CancelToken:
    def __init__(self) -> None:
        self._event = threading.Event()

    @property
    def cancelled(self) -> bool:
        return self._event.is_set()

    def cancel(self) -> None:
        self._event.set()


ProgressFn = Callable[[str, float], None]


@runtime_checkable
class ParseStatement(Protocol):
    def parse(
        self, request: ParseRequest, *, progress: ProgressFn | None = None, cancel: CancelToken | None = None
    ) -> ParseResult: ...


class InspectResult(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "description": (
                "What a file is, before any parsing: format, size, rule-detected bank and the transaction "
                "table's header."
            )
        },
    )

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
    def inspect(self, data: bytes, filename: str) -> InspectResult: ...


@runtime_checkable
class ValidateStatement(Protocol):
    def validate_csv(self, csv_text: str, *, default_currency: str | None = None) -> Quality: ...


@dataclass
class PageSlice:
    job_id: str
    offset: int
    limit: int
    total: int
    items: list[Transaction]


@runtime_checkable
class GetRunMetadata(Protocol):
    def get_run(self, run_id: str) -> dict[str, Any] | None: ...

    def get_job_rows(self, job_id: str, *, offset: int = 0, limit: int = 100) -> PageSlice | None: ...


@runtime_checkable
class RecordRun(Protocol):
    def record_run(self, meta: ProcessMetadata) -> bool: ...


class CheckResult(BaseModel):
    name: str
    ok: bool
    detail: str = ""
    seconds: float = 0.0


class Readiness(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "description": "Per-check results of a readiness probe; ``ready`` only when every check passed."
        }
    )
    ready: bool
    checks: list[CheckResult] = Field(default_factory=list)

    @property
    def failing(self) -> list[str]:
        return [c.name for c in self.checks if not c.ok]


@runtime_checkable
class CheckReadiness(Protocol):
    def ready(self) -> Readiness: ...


Scope = Literal["events", "all"]


@dataclass(frozen=True)
class LogReset:
    scope: Scope
    events: int
    runs: int = 0
    pages: int = 0
    wiped: bool = True


@runtime_checkable
class CancelRuns(Protocol):
    def active_runs(self) -> list[dict[str, Any]]: ...

    def cancel_run(self, run_id: str) -> bool: ...


@runtime_checkable
class ResetLogs(Protocol):
    def reset_logs(self, scope: str) -> LogReset: ...


@runtime_checkable
class PublicRunView(Protocol):
    def public_error(self, code: str | None, message: str | None) -> str: ...

    def public_metadata(self, meta: Any) -> Any: ...


@runtime_checkable
class ValidateAccounts(Protocol):
    def transactions_csv(self, transactions: Sequence[Transaction]) -> str: ...

    def checked_currency(self, currency: str | None) -> str | None: ...


@runtime_checkable
class SurfaceInput(Protocol):
    def checked_options(self, **given: Any) -> ParseOptions: ...

    def untrusted_label(self, text: str) -> str: ...


@runtime_checkable
class RunDeadline(Protocol):
    def default_limit(self, seconds: float) -> AbstractContextManager[None]: ...
