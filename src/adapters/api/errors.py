from __future__ import annotations

import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from adapters.api.status import http_status_for
from domain.kernel.errors import Code, OcrReaderError, spec_for

log = logging.getLogger("ocr_reader.api")


def problem(code: str, message: str) -> dict[str, Any]:
    spec = spec_for(code)
    return {"code": code, "message": message, "hint": spec.hint, "retryable": spec.retryable}


def problem_response(code: str, message: str, *, body: dict[str, Any] | None = None) -> JSONResponse:
    spec = spec_for(code)
    headers = {"Retry-After": str(spec.retry_after_s)} if spec.retry_after_s else None
    content = body if body is not None else {"error": problem(code, message)}
    return JSONResponse(content, status_code=http_status_for(code), headers=headers)


def not_found(message: str) -> JSONResponse:
    err = {"code": "not_found", "message": message, "hint": "Check the id.", "retryable": False}
    return JSONResponse({"error": err}, status_code=404)


def install_handlers(app: FastAPI) -> None:
    @app.exception_handler(OcrReaderError)
    async def _typed(request: Request, exc: OcrReaderError) -> JSONResponse:
        return problem_response(exc.code, str(exc))

    @app.exception_handler(RequestValidationError)
    async def _invalid(request: Request, exc: RequestValidationError) -> JSONResponse:
        first = exc.errors()[0] if exc.errors() else {}
        where = ".".join(str(p) for p in first.get("loc", ()) if p != "body")
        return problem_response(Code.INVALID_REQUEST, f"{where}: {first.get('msg', 'invalid request')}".strip(": "))

    @app.exception_handler(StarletteHTTPException)
    async def _http(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        if exc.status_code == 404:
            return not_found("No such endpoint.")
        err = {"code": "http_error", "message": str(exc.detail), "hint": "", "retryable": False}
        return JSONResponse({"error": err}, status_code=exc.status_code)

    @app.exception_handler(Exception)
    async def _unexpected(request: Request, exc: Exception) -> JSONResponse:
        log.exception("unhandled error on %s %s", request.method, request.url.path)
        return problem_response(Code.INTERNAL, "Unexpected error.")
