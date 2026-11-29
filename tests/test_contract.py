"""The report/metadata models are the port: any schema change must be deliberate (bump SCHEMA_VERSION)."""

from __future__ import annotations

import json
import os
from pathlib import Path

from ocr_reader import SCHEMA_VERSION, metadata_json_schema, report_json_schema

SNAP = Path(__file__).parent / "snapshots"


def _check(name: str, schema: dict) -> None:
    path = SNAP / f"{name}.v{SCHEMA_VERSION}.json"
    text = json.dumps(schema, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    if os.environ.get("UPDATE_SNAPSHOTS"):
        path.write_text(text)
    assert path.exists(), f"no snapshot {path.name}: review the schema, then write it with UPDATE_SNAPSHOTS=1"
    assert path.read_text() == text, (
        f"{name} schema changed. If intended: bump SCHEMA_VERSION (breaking) or rerun with UPDATE_SNAPSHOTS=1."
    )


def test_report_schema_is_stable():
    _check("report", report_json_schema())


def test_metadata_schema_is_stable():
    _check("metadata", metadata_json_schema())


def test_public_api():
    import ocr_reader

    for name in ("parse_statement", "build_service", "ReaderConfig", "ParseRequest", "ParseOptions", "ParseResult",
                 "StatementReport", "Transaction", "ProcessMetadata", "CancelToken", "OcrReaderError"):  # fmt: skip
        assert hasattr(ocr_reader, name), name
