"""Read side of stored jobs: the idempotency cache and paginated rows (``GetRunMetadata.get_job_rows``)."""

from __future__ import annotations

import contextlib
import hashlib
import re

from application.ports import ArtifactStore, EventSink, PageSlice, ParseOptions, ParseResult, ProgressFn
from domain.errors import InvalidRequest, OcrReaderError, StorageFailed
from domain.export import dialect_files
from domain.report import SCHEMA_VERSION, ProcessMetadata, StatementReport

JOB_ID = re.compile(r"^[0-9a-f]{16}$")
MAX_PAGE_ROWS = 1000
# What an ArtifactStore raises when it cannot load or save (OSError: disk; ValueError: bad path or JSON).
STORE_ERRORS = (OSError, ValueError, OcrReaderError)
# Options that change how a job runs, not what it produces: left out of the idempotency key.
NOT_IN_KEY = {"expected_csv_text", "use_cache"}


def idempotency_key(data: bytes, opts: ParseOptions, *, tool_version: str, model: str) -> str:
    """sha256 over the input, the output-shaping options, the tool and schema version and the model."""
    options = opts.model_dump_json(exclude=NOT_IN_KEY)
    parts = (data, *(text.encode() for text in (options, tool_version, model, SCHEMA_VERSION)))
    digest = hashlib.sha256()
    for part in parts:
        digest.update(len(part).to_bytes(8, "big"))
        digest.update(part)
    return digest.hexdigest()


def job_rows(store: ArtifactStore, job_id: str, offset: int, limit: int) -> PageSlice | None:
    """A page of the transactions in a stored job's report.json; None when the job is unknown."""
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
    """Artifact name -> file name of every output a run with these options must have stored."""
    files = {"metadata": "metadata.json", "report": "report.json", "csv": "parsed.csv"}
    if opts.wide:
        files["wide_csv"] = "parsed_wide.csv"
    return files | {f"{stem}_csv": f"{stem}.csv" for d in opts.dialects for stem in dialect_files(d, accounts)}


def cached_result(
    store: ArtifactStore,
    events: EventSink,
    key: str,
    filename: str,
    opts: ParseOptions,
    progress: ProgressFn | None,
    trace_id: str | None = None,
) -> ParseResult | None:
    """The stored result of an earlier verified run with this idempotency key and every requested output. Another
    ``filename`` is a miss: the stored CSV and metadata name the file they were read from."""
    load = getattr(store, "load_text", None)
    if load is None or not opts.use_cache or opts.expected_csv_text is not None:
        return None  # expected rows are scored against a fresh run: they are not part of the key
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
        if meta.status != "ok" or meta.idempotency_key != key:  # the job id is only the key's first 16 characters
            return None
        # A run rewrites metadata.json before its other outputs: changed since the first load, they may be mixed.
        if meta.input.filename != filename or load(job_id, "metadata.json") != first:
            return None
        report = StatementReport.model_validate_json(loaded["report"][0])
    # Unreadable cache (a pydantic ValidationError is a ValueError, and its text quotes the document): parse again.
    except STORE_ERRORS as exc:
        events.emit("job.cache_error", job_id=job_id, trace_id=trace_id, error=type(exc).__name__)
        return None
    events.emit("job.cached", job_id=job_id, run_id=meta.run_id, trace_id=trace_id, status=meta.status)
    if progress:
        with contextlib.suppress(Exception):  # a broken callback must not break the job
            progress("done", 1.0)
    artifacts = {name: location for name, (_, location) in loaded.items()}
    return ParseResult(job_id=job_id, report=report, metadata=meta, csv=loaded["csv"][0], artifacts=artifacts)
