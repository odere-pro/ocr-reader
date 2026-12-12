"""Storage failures: the host path stays in the event log and never reaches the result an interface returns."""

from __future__ import annotations

import pytest

from adapters.store.memory import MemoryArtifactStore

from .test_use_case import hb_csv, req, service

HOST_PATH = "/Users/someone/out/secret"


class _FailingStore(MemoryArtifactStore):
    def __init__(self, error: Exception) -> None:
        super().__init__()
        self.error = error

    def save_bytes(self, job_id, name, data):
        raise self.error


@pytest.mark.req("REQ-13")
@pytest.mark.parametrize(
    "error", [PermissionError(13, "Permission denied", HOST_PATH), ValueError(f"refusing to write outside {HOST_PATH}")]
)
def test_storage_failure_names_only_the_exception_type(error):
    svc, _, events = service()
    svc.store = _FailingStore(error)
    r = svc.parse(req(*hb_csv()))
    assert (r.metadata.status, r.metadata.error_code) == ("failed", "storage_error")
    assert r.metadata.error == f"could not store outputs: {type(error).__name__}"
    assert r.report.transactions  # the in-memory result is kept
    detail = next(fields for name, fields in events.events if name == "store.error")
    assert HOST_PATH in detail["error"]


@pytest.mark.req("REQ-13")
def test_unreadable_cache_is_logged_without_document_text():
    svc, store, events = service()
    r = svc.parse(req(*hb_csv()))
    store.files[f"{r.job_id}/report.json"] = b'{"transactions": "SE4550000000058398257466"}'
    assert svc.parse(req(*hb_csv(), use_cache=True)).ok
    logged = next(fields for name, fields in events.events if name == "job.cache_error")
    assert logged["error"] == "ValidationError"


@pytest.mark.req("REQ-13")
def test_unreadable_stored_report_names_only_the_exception_type():
    svc, store, _ = service()
    r = svc.parse(req(*hb_csv()))
    store.files[f"{r.job_id}/report.json"] = b'{"transactions": "SE4550000000058398257466"}'
    with pytest.raises(Exception, match=r"unreadable: ValidationError$"):
        svc.get_job_rows(r.job_id)
