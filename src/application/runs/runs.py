from __future__ import annotations

import contextlib
import hashlib
import re

from application.ports import ArtifactReader, EventSink, PageSlice, ParseOptions, ParseResult, ProgressFn
from domain.checks.export import dialect_files
from domain.kernel.errors import InvalidRequest, OcrReaderError, StorageFailed
from domain.kernel.report import SCHEMA_VERSION, ProcessMetadata, StatementReport

JOB_ID = re.compile(r"^[0-9a-f]{16}$")
MAX_PAGE_ROWS = 1000
STORE_ERRORS = (OSError, ValueError, OcrReaderError)
NOT_IN_KEY = {"expected_csv_text", "use_cache"}


def idempotency_key(data: bytes, opts: ParseOptions, *, tool_version: str, model: str) -> str:
    options = opts.model_dump_json(exclude=NOT_IN_KEY)
    parts = (data, *(text.encode() for text in (options, tool_version, model, SCHEMA_VERSION)))
    digest = hashlib.sha256()
    for part in parts:
        digest.update(len(part).to_bytes(8, "big"))
        digest.update(part)
    return digest.hexdigest()


def job_rows(store: ArtifactReader, job_id: str, offset: int, limit: int) -> PageSlice | None:
    if not JOB_ID.match(job_id):
        raise InvalidRequest("job_id must be 16 lowercase hex characters")
    if offset < 0 or not 1 <= limit <= MAX_PAGE_ROWS:
        raise InvalidRequest(f"need offset >= 0 and 1 <= limit <= {MAX_PAGE_ROWS}")
    load = getattr(store, "load_text", None)
    loaded = load(job_id, "report.json") if load is not None else None
    if loaded is None:
        return None
    try:
        report = StatementReport.model_validate_json(loaded[0])
    except ValueError as exc:
        raise StorageFailed(f"stored report of job {job_id} is unreadable: {type(exc).__name__}") from exc
    tx = report.transactions
    return PageSlice(job_id=job_id, offset=offset, limit=limit, total=len(tx), items=tx[offset : offset + limit])


def output_files(opts: ParseOptions, accounts: int) -> dict[str, str]:
    files = {"metadata": "metadata.json", "report": "report.json", "csv": "parsed.csv"}
    if opts.wide:
        files["wide_csv"] = "parsed_wide.csv"
    return files | {f"{stem}_csv": f"{stem}.csv" for d in opts.dialects for stem in dialect_files(d, accounts)}


def cached_result(
    store: ArtifactReader,
    events: EventSink,
    key: str,
    filename: str,
    opts: ParseOptions,
    progress: ProgressFn | None,
    trace_id: str | None = None,
) -> ParseResult | None:
    load = getattr(store, "load_text", None)
    if load is None or not opts.use_cache or opts.expected_csv_text is not None:
        return None
    job_id = store.find_job(key)
    if job_id is None:
        return None
    try:
        first = load(job_id, "metadata.json")
        if first is None:
            return None
        meta = ProcessMetadata.model_validate_json(first[0])
        files = output_files(opts, len(meta.quality.accounts))
        loaded = {name: first if name == "metadata" else load(job_id, file) for name, file in files.items()}
        if any(item is None for item in loaded.values()):
            return None
        if meta.status != "ok" or meta.idempotency_key != key:
            return None
        if meta.input.filename != filename or load(job_id, "metadata.json") != first:
            return None
        report = StatementReport.model_validate_json(loaded["report"][0])
    except STORE_ERRORS as exc:
        events.emit("job.cache_error", job_id=job_id, trace_id=trace_id, error=type(exc).__name__)
        return None
    events.emit("job.cached", job_id=job_id, run_id=meta.run_id, trace_id=trace_id, status=meta.status)
    if progress:
        with contextlib.suppress(Exception):
            progress("done", 1.0)
    artifacts = {name: location for name, (_, location) in loaded.items()}
    return ParseResult(job_id=job_id, report=report, metadata=meta, csv=loaded["csv"][0], artifacts=artifacts)
