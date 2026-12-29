from __future__ import annotations

from typing import Any

MIB = 1024 * 1024


def limits() -> list[dict[str, str]]:
    from adapters.api.app import DEFAULT_MAX_JOBS
    from adapters.readers.detect import MAX_UNZIPPED
    from adapters.readers.images import MAX_PIXELS
    from adapters.readers.ofx import MAX_TXNS
    from adapters.readers.registry import MAX_PDF_PAGES
    from adapters.readers.sheets import MAX_COLS, MAX_ROWS
    from wiring import ReaderConfig

    config = ReaderConfig()
    return [
        {"name": "File size", "value": f"{config.max_bytes // MIB} MiB"},
        {"name": "Unpacked size of a zip file", "value": f"{MAX_UNZIPPED // MIB} MiB"},
        {"name": "Pages of a PDF", "value": f"{MAX_PDF_PAGES:,}"},
        {"name": "Pixels of an image", "value": f"{MAX_PIXELS:,}"},
        {"name": "Rows of a sheet", "value": f"{MAX_ROWS:,}"},
        {"name": "Columns of a sheet", "value": f"{MAX_COLS:,}"},
        {"name": "Transactions of an OFX file", "value": f"{MAX_TXNS:,}"},
        {"name": "Model calls at one time", "value": f"{config.max_concurrent_model_calls:,}"},
        {"name": "API jobs at one time", "value": f"{DEFAULT_MAX_JOBS:,}"},
    ]


def errors() -> list[dict[str, Any]]:
    from adapters.api.status import HTTP_STATUS
    from adapters.cli.exits import EXIT_CODES
    from domain.kernel.errors import ERROR_SPECS, FAULT_GROUPS

    group = {code: name for name, codes in FAULT_GROUPS.items() for code in codes}
    return [
        {
            "code": str(code),
            "group": group[code],
            "http": HTTP_STATUS[code],
            "exit": EXIT_CODES[code],
            "retry": bool(spec.retryable),
            "todo": spec.hint,
        }
        for code, spec in ERROR_SPECS.items()
    ]
