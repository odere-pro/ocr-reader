"""The four tools over the inbound ports. Every call returns a ``CallToolResult``: structured data on
success; on failure ``isError`` with ``{code, message, hint, retryable}`` taken from ``domain.errors.ERROR_SPECS``.
Previews and pages are bounded so a 3,000-row statement never floods the calling agent's context window.

``STORE_PAGE`` is the number of rows per read of the stored report while filtering. A parse without
``timeout_s`` gets ``DEFAULT_TIMEOUT_S``: room for a long scan, and an end for a file that never finishes. An
unexpected error carries no internals in its message. The tool refuses a payload before decoding it. A
cancelled MCP call tells the job to stop at its next checkpoint. anyio copies the context into the thread. The
result lists artifact names only, because the store's locations are host paths.
"""

from __future__ import annotations

import base64
import binascii
import functools
import json
import logging
import uuid
from collections.abc import Callable
from decimal import Decimal, InvalidOperation
from typing import Any

import anyio.to_thread
from mcp.types import CallToolResult, TextContent
from pydantic import ValidationError

from adapters.mcp.resources import NOT_FOUND_HINT, public_error
from adapters.mcp.sandbox import PathSandbox
from application import job_scope
from application.parse_options import checked_currency, checked_options
from application.ports import (
    CancelToken,
    GetRunMetadata,
    InspectStatement,
    ParseRequest,
    ParseResult,
    ParseStatement,
    ValidateStatement,
)
from domain.errors import FileTooLarge, InvalidRequest, OcrReaderError, spec_for
from domain.report import Transaction

INTERFACE = "mcp"
DEFAULT_PREVIEW_ROWS = 20
MAX_PREVIEW_ROWS = 100
DEFAULT_PAGE_LIMIT = 100
MAX_PAGE_LIMIT = 200
STORE_PAGE = 1000
DEFAULT_TIMEOUT_S = 3600
log = logging.getLogger("ocr_reader.mcp")


class Service(ParseStatement, InspectStatement, ValidateStatement, GetRunMetadata):
    """What the tools need from the one service: the four inbound ports."""


def ok(data: dict[str, Any]) -> CallToolResult:
    return CallToolResult(
        content=[TextContent(type="text", text=json.dumps(data, default=str))], structuredContent=data
    )


def error_result(payload: dict[str, Any]) -> CallToolResult:
    return CallToolResult(
        content=[TextContent(type="text", text=json.dumps(payload, default=str))],
        structuredContent=payload,
        isError=True,
    )


class NotFound(OcrReaderError):
    """A stored job or run is unknown (not in ``ERROR_SPECS``: it has no CLI exit code or retry advice)."""

    def to_dict(self) -> dict[str, object]:
        return {"code": "not_found", "message": str(self), "hint": NOT_FOUND_HINT, "retryable": False}


def guarded(fn: Callable[..., Any]) -> Callable[..., Any]:
    """Run a tool body: typed errors become error results with their spec hint; anything else is logged and
    reported as ``internal`` without details."""

    @functools.wraps(fn)
    async def wrapper(*args: Any, **kwargs: Any) -> CallToolResult:
        try:
            return ok(await fn(*args, **kwargs))
        except ToolFailure as exc:
            return error_result(exc.payload)
        except OcrReaderError as exc:
            return error_result(exc.to_dict())
        except Exception:
            log.exception("unexpected error in MCP tool %s", fn.__name__)
            return error_result(OcrReaderError("Unexpected error.").to_dict())

    return wrapper


class ToolFailure(Exception):
    """A failure that already is a payload (a failed run carries its run_id)."""

    def __init__(self, payload: dict[str, Any]) -> None:
        super().__init__(payload.get("message", ""))
        self.payload = payload


async def in_thread[T](
    fn: Callable[..., T], *args: Any, limiter: anyio.CapacityLimiter | None = None, **kwargs: Any
) -> T:
    return await anyio.to_thread.run_sync(
        functools.partial(fn, *args, **kwargs), abandon_on_cancel=True, limiter=limiter
    )


def decimal_of(value: str | float | int | None, name: str) -> Decimal | None:
    if value is None:
        return None
    try:
        out = Decimal(str(value).strip())
    except InvalidOperation as exc:
        raise InvalidRequest(f"{name} must be a number") from exc
    if not out.is_finite():
        raise InvalidRequest(f"{name} must be a number")
    return out


class Toolkit:
    def __init__(
        self,
        service: Callable[[], Service],
        sandbox: PathSandbox,
        max_bytes: int,
        limiter: anyio.CapacityLimiter | None = None,
    ) -> None:
        self.service, self.sandbox, self.max_bytes, self.limiter = service, sandbox, max_bytes, limiter

    def load(self, file_path: str | None, content_base64: str | None, filename: str | None) -> tuple[bytes, str]:
        """The file's bytes and name from exactly one of a sandboxed path or base64 content."""
        if (file_path is None) == (content_base64 is None):
            raise InvalidRequest("give exactly one of file_path and content_base64")
        if file_path is not None:
            data, name = self.sandbox.read(file_path, self.max_bytes)
            return data, filename or name
        content_base64 = content_base64 or ""
        if len(content_base64) > self.max_bytes * 4 // 3 + 8:
            raise FileTooLarge(f"content is over the limit of {self.max_bytes} bytes")
        try:
            data = base64.b64decode(content_base64, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise InvalidRequest("content_base64 is not valid base64") from exc
        return data, (filename or "statement").replace("\\", "/").rsplit("/", 1)[-1] or "statement"

    async def inspect(self, file_path: str | None, content_base64: str | None, filename: str | None) -> dict[str, Any]:
        data, name = self.load(file_path, content_base64, filename)
        result = await in_thread(self.service().inspect, data, name, limiter=self.limiter)
        return result.model_dump(mode="json")

    async def parse(
        self,
        file_path: str | None,
        content_base64: str | None,
        filename: str | None,
        preview_rows: int,
        **options: Any,
    ) -> dict[str, Any]:
        checked = checked_options(**options)
        data, name = self.load(file_path, content_base64, filename)
        try:
            request = ParseRequest(
                data=data, filename=name, options=checked, interface=INTERFACE, trace_id=uuid.uuid4().hex
            )
        except ValidationError as exc:
            raise InvalidRequest(str(exc.errors()[0]["msg"])) from exc
        token = CancelToken()
        try:
            with job_scope.default_limit(DEFAULT_TIMEOUT_S):
                result = await in_thread(self.service().parse, request, cancel=token, limiter=self.limiter)
        except BaseException:
            token.cancel()
            raise
        meta = result.metadata
        if meta.status == "failed":
            code = meta.error_code or "internal"
            spec = spec_for(code)
            raise ToolFailure(
                {"code": code, "message": public_error(code, meta.error), "hint": spec.hint,
                 "retryable": spec.retryable, "run_id": meta.run_id, "job_id": result.job_id}
            )  # fmt: skip
        return summary(result, max(0, min(preview_rows, MAX_PREVIEW_ROWS)))

    async def transactions(
        self,
        job_id: str,
        offset: int,
        limit: int,
        min_amount: str | float | None,
        max_amount: str | float | None,
        search_text: str | None,
        needs_review_only: bool = False,
    ) -> dict[str, Any]:
        low, high = decimal_of(min_amount, "min_amount"), decimal_of(max_amount, "max_amount")
        needle = (search_text or "").strip().lower()
        if offset < 0 or limit < 1:
            raise InvalidRequest("need offset >= 0 and limit >= 1")
        limit = min(limit, MAX_PAGE_LIMIT)
        service = self.service()
        if low is None and high is None and not needle and not needs_review_only:
            page = await in_thread(service.get_job_rows, job_id, offset=offset, limit=limit, limiter=self.limiter)
            if page is None:
                raise NotFound(f"No stored job {job_id}.")
            total, items = page.total, page.items
        else:
            matches = await in_thread(
                self._filtered, job_id, low, high, needle, needs_review_only, limiter=self.limiter
            )
            total, items = len(matches), matches[offset : offset + limit]
        return {
            "job_id": job_id, "offset": offset, "limit": limit, "total": total,
            "has_more": offset + len(items) < total, "items": [t.model_dump(mode="json") for t in items],
        }  # fmt: skip

    def _filtered(
        self, job_id: str, low: Decimal | None, high: Decimal | None, needle: str, review: bool = False
    ) -> list[Transaction]:
        service, found, offset = self.service(), [], 0
        while True:
            page = service.get_job_rows(job_id, offset=offset, limit=STORE_PAGE)
            if page is None:
                raise NotFound(f"No stored job {job_id}.")
            for t in page.items:
                if review and t.balance_verified is True:
                    continue
                if (low is None or t.amount >= low) and (high is None or t.amount <= high):
                    parts = (t.description, t.counterparty, t.reference, t.bank_reference)
                    haystack = " ".join(p or "" for p in parts).lower()
                    if not needle or needle in haystack:
                        found.append(t)
            offset += STORE_PAGE
            if offset >= page.total:
                return found

    async def validate(self, csv_text: str, default_currency: str | None) -> dict[str, Any]:
        currency = checked_currency(default_currency)
        quality = await in_thread(
            self.service().validate_csv, csv_text, default_currency=currency, limiter=self.limiter
        )
        return quality.model_dump(mode="json")


def summary(result: ParseResult, preview_rows: int) -> dict[str, Any]:
    """Run facts, totals and at most ``preview_rows`` transactions."""
    meta, report = result.metadata, result.report
    shown = report.transactions[:preview_rows]
    return {
        "job_id": result.job_id,
        "run_id": meta.run_id,
        "status": meta.status,
        "straight_through": meta.quality.straight_through,
        "data_verified": meta.quality.data_verified,
        **report.model_dump(mode="json", exclude={"transactions", "schema_version"}),
        "total_rows": len(report.transactions),
        "balance_check": meta.quality.balance_check.model_dump(mode="json"),
        "review_reasons": meta.quality.review_reasons,
        "warnings": meta.quality.warnings[:20],
        "artifacts": sorted(result.artifacts),
        "preview": [t.model_dump(mode="json") for t in shown],
        "preview_truncated": len(shown) < len(report.transactions),
        "next": "Use get_statement_transactions(job_id, offset, limit) for more rows.",
    }
