"""Bank-statement reader: any statement file in → standard report + CSV + process metadata out, local models only.

Library use (the supported interface)::

    from ocr_reader import parse_statement

    result = parse_statement("statement.pdf")
    result.report.transactions      # list[Transaction] — the port
    result.csv                      # standard-schema CSV text
    result.metadata.quality         # straight_through, balance check, error rate, …

``parse_statement`` reuses one service per config (HTTP pool, run store), closed when the process exits. For custom
wiring (your own storage, telemetry, fakes in tests) or an explicit lifetime (a web app's lifespan) use
``with build_service(config, store=..., ...) as service:``.
"""

from __future__ import annotations

import atexit
import threading
from pathlib import Path
from typing import Any

from application.pipeline import ParseStatementService
from application.ports import CancelToken, ParseOptions, ParseRequest, ParseResult, ParseStatement
from domain.errors import ConfigurationError, OcrReaderError
from domain.report import (
    SCHEMA_VERSION,
    ProcessMetadata,
    StatementReport,
    Transaction,
    metadata_json_schema,
    report_json_schema,
)
from wiring import ReaderConfig, build_service

__all__ = [
    "SCHEMA_VERSION",
    "CancelToken",
    "ConfigurationError",
    "OcrReaderError",
    "ParseOptions",
    "ParseRequest",
    "ParseResult",
    "ParseStatement",
    "ProcessMetadata",
    "ReaderConfig",
    "StatementReport",
    "Transaction",
    "build_service",
    "metadata_json_schema",
    "parse_statement",
    "report_json_schema",
]


def parse_statement(
    source: str | Path | bytes,
    *,
    filename: str | None = None,
    config: ReaderConfig | None = None,
    **options: Any,
) -> ParseResult:
    """Parse one statement file with the default local adapters. ``options`` are ``ParseOptions`` fields."""
    service = _default_service(config or ReaderConfig())
    if isinstance(source, bytes):
        request = ParseRequest(data=source, filename=filename, options=ParseOptions(**options), interface="library")
    else:
        request = ParseRequest(
            path=Path(source), filename=filename, options=ParseOptions(**options), interface="library"
        )
    return service.parse(request)


_default_services: dict[str, ParseStatementService] = {}
_default_lock = threading.Lock()
_atexit_registered = False


def _with_absolute_paths(config: ReaderConfig) -> ReaderConfig:
    """A long-lived service must not follow the caller's later ``chdir``."""
    paths = {name: value.resolve() for name, value in config if isinstance(value, Path)}
    registries = [p.resolve() for p in config.extra_bank_registries]
    return config.model_copy(update={**paths, "extra_bank_registries": registries})


def _default_service(config: ReaderConfig) -> ParseStatementService:
    """One long-lived service per config, built on first use and closed at interpreter exit."""
    global _atexit_registered
    config = _with_absolute_paths(config)
    key = config.model_dump_json()
    with _default_lock:
        service = _default_services.get(key)
        if service is None:
            service = _default_services[key] = build_service(config)
            if not _atexit_registered:
                atexit.register(_close_default_services)
                _atexit_registered = True
        return service


def _close_default_services() -> None:
    with _default_lock:
        services = list(_default_services.values())
        _default_services.clear()
    for service in services:
        service.close()


def main() -> None:  # console script: developer CLI
    from adapters.cli import main as cli_main

    cli_main()
