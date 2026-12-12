"""HTTP endpoints. Handlers parse the HTTP request, call one inbound port in a worker thread and map the
result; error codes and statuses come from ``domain.errors.ERROR_SPECS``. Only a refused ``Origin`` is a plain 403.

The interfaces in ``SHARED_INTERFACES`` run in processes without this server's run database. When the client
hangs up, the result is None and nobody reads it.
"""

from __future__ import annotations

import functools
import json
from collections.abc import Callable
from dataclasses import asdict
from typing import Annotated, Any
from urllib.parse import urlsplit

import anyio.to_thread
from fastapi import APIRouter, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import JSONResponse, PlainTextResponse, Response
from pydantic import ValidationError

from adapters.api.errors import not_found, problem, problem_response
from adapters.api.schemas import ParseResponse, ValidateBody
from adapters.api.upload import read_body, read_upload, safe_filename, trace_id
from application.cancel_runs import CancelRuns
from application.log_reset import ResetLogs
from application.parse_options import checked_currency, checked_options
from application.ports import (
    CancelToken,
    CheckReadiness,
    GetRunMetadata,
    InspectResult,
    InspectStatement,
    PageSlice,
    ParseRequest,
    ParseResult,
    ParseStatement,
    RecordRun,
    ValidateStatement,
)
from application.public_view import public_error, public_metadata
from application.validate_accounts import transactions_csv
from domain.errors import InvalidRequest
from domain.report import ProcessMetadata, Quality

INTERFACE = "api"


class Service(
    ParseStatement,
    InspectStatement,
    ValidateStatement,
    GetRunMetadata,
    RecordRun,
    CheckReadiness,
    ResetLogs,
    CancelRuns,
):
    """What the app needs from the one service: the eight inbound ports."""


async def in_thread[T](
    fn: Callable[..., T], *args: Any, limiter: anyio.CapacityLimiter | None = None, **kwargs: Any
) -> T:
    """Run blocking service code off the event loop (parsing takes seconds to minutes), under the app's limiter."""
    return await anyio.to_thread.run_sync(functools.partial(fn, *args, **kwargs), limiter=limiter)


async def cancellable_in_thread[T](request: Request, fn: Callable[..., T], *args: Any, **kwargs: Any) -> T | None:
    """Run ``fn(..., cancel=token)`` off the loop; a cancelled task or a dropped client sets the token.

    ``abandon_on_cancel`` lets the cancellation through while the thread runs (the job stops at its next checkpoint).
    Returns None when the client went away before the job finished.
    """
    token = CancelToken()
    result: list[T] = []

    async def watch(scope: anyio.CancelScope) -> None:
        while not await request.is_disconnected():  # noqa: ASYNC110 (ASGI has no disconnect event to wait on)
            await anyio.sleep(DISCONNECT_POLL_S)
        token.cancel()
        scope.cancel()

    try:
        async with anyio.create_task_group() as tg:
            tg.start_soon(watch, tg.cancel_scope)
            result.append(
                await anyio.to_thread.run_sync(
                    functools.partial(fn, *args, cancel=token, **kwargs),
                    abandon_on_cancel=True,
                    limiter=limiter_of(request),
                )
            )
            tg.cancel_scope.cancel()
    except BaseException:
        token.cancel()
        raise
    return result[0] if result else None


def service_of(request: Request) -> Service:
    return request.app.state.service


def limiter_of(request: Request) -> anyio.CapacityLimiter:
    """The app's one limiter for service work (health checks stay off it)."""
    return request.app.state.limiter


def limit_of(request: Request) -> int:
    return request.app.state.max_upload_bytes


def failed_response(result: ParseResult) -> JSONResponse:
    """A failed run: the status of its error code and the public ProcessMetadata (run_id, warnings, timings)."""
    meta = result.metadata
    code = meta.error_code or "internal"
    message = public_error(code, meta.error)
    body = public_metadata(meta.model_dump(mode="json")) | {"problem": problem(code, message)}
    return problem_response(code, message, body=body)


def from_this_computer(origin: str | None) -> bool:
    """True for a local page, and for a client that is no browser (it sends no ``Origin``)."""
    try:
        return origin is None or urlsplit(origin).hostname in LOOPBACK_ORIGINS
    except ValueError:
        return False


DISCONNECT_POLL_S = 0.25
MAX_RUN_BYTES = 1024 * 1024
SHARED_INTERFACES = ("worker", "cli")
RESET_CONFIRM = "reset"
LOOPBACK_ORIGINS = frozenset({"127.0.0.1", "localhost", "::1"})
router = APIRouter()


@router.get("/health/live")
async def live() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/health/ready", response_model=None)
async def ready(request: Request) -> JSONResponse:
    """200 when the run DB and the model server answer (short timeouts), else 503 naming the failing checks."""
    result = await in_thread(service_of(request).ready)
    body = {
        "status": "ready" if result.ready else "not_ready",
        "failing": result.failing,
        "checks": [c.model_dump(mode="json") for c in result.checks],
    }
    return JSONResponse(body, status_code=200 if result.ready else 503)


@router.post("/v1/statements/inspect", form_limits={"max_files": 1})
async def inspect(request: Request, file: Annotated[UploadFile, File()]) -> InspectResult:
    data = await read_upload(file, limit_of(request))
    return await in_thread(service_of(request).inspect, data, safe_filename(file.filename), limiter=limiter_of(request))


@router.post("/v1/statements/parse", response_model=None, form_limits={"max_files": 1})
async def parse(
    request: Request,
    file: Annotated[UploadFile, File()],
    dialects: Annotated[list[str] | None, Form()] = None,
    wide: Annotated[bool | None, Form()] = None,
    use_agents: Annotated[bool | None, Form()] = None,
    pages: Annotated[str | None, Form()] = None,
    timeout_s: Annotated[float | None, Form()] = None,
    day_first: Annotated[bool | None, Form()] = None,
    default_currency: Annotated[str | None, Form()] = None,
    force_ocr: Annotated[bool | None, Form()] = None,
    use_cache: Annotated[bool | None, Form()] = None,
) -> Response:
    options = checked_options(
        dialects=dialects, wide=wide, use_agents=use_agents, pages=pages, timeout_s=timeout_s, day_first=day_first,
        default_currency=default_currency, force_ocr=force_ocr, use_cache=use_cache,
    )  # fmt: skip
    data = await read_upload(file, limit_of(request))
    try:
        req = ParseRequest(
            data=data, filename=safe_filename(file.filename), options=options, interface=INTERFACE,
            trace_id=trace_id(request),
        )  # fmt: skip
    except ValidationError as exc:
        raise InvalidRequest(str(exc.errors()[0]["msg"])) from exc
    result = await cancellable_in_thread(request, service_of(request).parse, req)
    if result is None:
        return Response(status_code=499)
    if result.metadata.status == "failed":
        return failed_response(result)
    if "text/csv" in request.headers.get("accept", ""):
        straight = str(result.metadata.quality.straight_through).lower()
        headers = {"X-OCR-Reader-Run-Id": result.metadata.run_id, "X-OCR-Reader-Straight-Through": straight}
        return PlainTextResponse(result.csv, media_type="text/csv; charset=utf-8", headers=headers)
    body = ParseResponse(
        job_id=result.job_id, run_id=result.metadata.run_id, status=result.metadata.status,
        report=result.report, metadata=result.metadata, csv=result.csv,
    )  # fmt: skip
    out = body.model_dump(mode="json")
    return JSONResponse(out | {"metadata": public_metadata(out["metadata"])})


@router.post("/v1/statements/validate")
async def validate(request: Request) -> Quality:
    """Body: JSON ``{"csv": "..."}`` or ``{"transactions": [...]}`` (or a bare transaction array), plus optional
    ``default_currency``; or the CSV text itself as ``text/csv``."""
    raw = await read_body(request, limit_of(request))
    if request.headers.get("content-type", "").startswith("application/json"):
        try:
            payload = json.loads(raw or b"null")
            body = ValidateBody.model_validate({"transactions": payload} if isinstance(payload, list) else payload)
        except (ValueError, ValidationError) as exc:
            raise InvalidRequest(
                f'body must be JSON like {{"csv": ...}}, {{"transactions": [...]}} or a transaction array: '
                f"{str(exc)[:200]}"
            ) from exc
        text = body.csv if body.csv is not None else transactions_csv(body.transactions or [])
        currency = body.default_currency
    else:
        try:
            text, currency = raw.decode("utf-8-sig"), request.query_params.get("default_currency")
        except UnicodeDecodeError as exc:
            raise InvalidRequest("CSV text must be UTF-8") from exc
    return await in_thread(
        service_of(request).validate_csv,
        text,
        default_currency=checked_currency(currency),
        limiter=limiter_of(request),
    )


@router.get("/v1/jobs/{job_id}/transactions", response_model=None)
async def job_transactions(
    request: Request, job_id: str, offset: Annotated[int, Query()] = 0, limit: Annotated[int, Query()] = 100
) -> Response:
    page: PageSlice | None = await in_thread(
        service_of(request).get_job_rows, job_id, offset=offset, limit=limit, limiter=limiter_of(request)
    )
    if page is None:
        return not_found(f"No stored job {job_id}.")
    items = [t.model_dump(mode="json") for t in page.items]
    return JSONResponse(
        {"job_id": page.job_id, "offset": page.offset, "limit": page.limit, "total": page.total, "items": items}
    )


@router.get("/v1/runs/active")
async def active_runs(request: Request) -> JSONResponse:
    """Jobs in progress, of every process on this run database. Off the limiter: running jobs may fill it."""
    return JSONResponse({"jobs": await in_thread(service_of(request).active_runs)})


@router.post("/v1/runs/{run_id}/cancel", status_code=202, response_model=None)
async def cancel_run(request: Request, run_id: str) -> JSONResponse:
    """Ask a running job to stop. It ends ``failed`` with ``cancelled``, also while it waits for the model."""
    if not from_this_computer(request.headers.get("origin")):
        raise HTTPException(403, "only a page on this computer may cancel a run")
    if not await in_thread(service_of(request).cancel_run, run_id):
        return not_found(f"No running run {run_id}.")
    return JSONResponse({"run_id": run_id, "state": "cancelling"}, status_code=202)


@router.get("/v1/runs/{run_id}", response_model=None)
async def run_metadata(request: Request, run_id: str) -> Response:
    run = await in_thread(service_of(request).get_run, run_id, limiter=limiter_of(request))
    return JSONResponse(public_metadata(run)) if run is not None else not_found(f"No stored run {run_id}.")


@router.post("/v1/runs", status_code=201)
async def record_run(request: Request) -> JSONResponse:
    """Body: the metadata of a run of the worker or the host CLI. 201 when stored, 200 when that run is known."""
    raw = await read_body(request, MAX_RUN_BYTES)
    try:
        meta = ProcessMetadata.model_validate_json(raw)
    except ValidationError as exc:
        raise InvalidRequest("body must be the ProcessMetadata of one run") from exc
    if meta.interface not in SHARED_INTERFACES:
        raise InvalidRequest("only runs of the worker and the CLI are recorded here")
    stored = await in_thread(service_of(request).record_run, meta, limiter=limiter_of(request))
    return JSONResponse({"run_id": meta.run_id, "stored": stored}, status_code=201 if stored else 200)


@router.delete("/v1/logs")
async def reset_logs(
    request: Request,
    confirm: Annotated[str, Query(description=f"Must be '{RESET_CONFIRM}'.")] = "",
    scope: Annotated[str, Query(description="events: the log. all: the log and the run history.")] = "events",
) -> JSONResponse:
    """Delete the log. Running jobs (not stalled ones) keep their events; job files and recipes are never touched."""
    if not from_this_computer(request.headers.get("origin")):
        raise HTTPException(403, "only a page on this computer may reset the log")
    if confirm != RESET_CONFIRM:
        raise InvalidRequest(f"nothing was deleted: add confirm={RESET_CONFIRM}")
    done = await in_thread(service_of(request).reset_logs, scope, limiter=limiter_of(request))
    return JSONResponse(asdict(done))
