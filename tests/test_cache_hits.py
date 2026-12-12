"""What counts as a cache hit: a verified stored run of this exact key with every requested output present."""

from __future__ import annotations

import pytest

from adapters.store.memory import MemoryArtifactStore

from .test_use_case import hb_csv, req, service

SHAPED = {"wide": True, "dialects": ["handelsbanken"]}


def _edit_meta(store, job_id: str, old: str, new: str) -> None:
    path = f"{job_id}/metadata.json"
    text = store.files[path].decode()
    assert old in text
    store.files[path] = text.replace(old, new).encode()


@pytest.mark.req("REQ-07")
@pytest.mark.parametrize("status", ["needs_review", "failed"])
def test_only_an_ok_run_is_a_hit(status):
    svc, store, _ = service()
    first = svc.parse(req(*hb_csv()))
    _edit_meta(store, first.job_id, '"status": "ok"', f'"status": "{status}"')
    again = svc.parse(req(*hb_csv(), use_cache=True))
    assert again.metadata.run_id != first.metadata.run_id
    assert again.metadata.status == "ok"


@pytest.mark.req("REQ-07")
def test_a_job_id_shared_with_another_key_is_a_miss():
    svc, store, _ = service()
    first = svc.parse(req(*hb_csv()))
    key = first.metadata.idempotency_key
    _edit_meta(store, first.job_id, key, key[:16] + "0" * 48)
    assert svc.parse(req(*hb_csv(), use_cache=True)).metadata.run_id != first.metadata.run_id


@pytest.mark.req("REQ-07")
def test_a_hit_lists_the_requested_wide_and_dialect_files():
    svc, _, events = service()
    first = svc.parse(req(*hb_csv(), **SHAPED))
    hit = svc.parse(req(*hb_csv(), use_cache=True, **SHAPED))
    assert "job.cached" in events.names()
    assert hit.artifacts == first.artifacts
    assert {"wide_csv", "handelsbanken_csv"} <= set(hit.artifacts)


@pytest.mark.req("REQ-07")
@pytest.mark.parametrize("missing", ["parsed_wide.csv", "handelsbanken.csv"])
def test_a_missing_requested_file_is_a_miss(missing):
    svc, store, events = service()
    first = svc.parse(req(*hb_csv(), **SHAPED))
    del store.files[f"{first.job_id}/{missing}"]
    again = svc.parse(req(*hb_csv(), use_cache=True, **SHAPED))
    assert "job.cached" not in events.names()
    assert f"{again.job_id}/{missing}" in store.files


@pytest.mark.req("REQ-07")
def test_same_bytes_under_another_filename_are_a_miss():
    svc, _, events = service()
    name, data = hb_csv()
    svc.parse(req(name, data))
    other = svc.parse(req("other.csv", data, use_cache=True))
    assert "job.cached" not in events.names()
    assert other.metadata.input.filename == "other.csv"
    assert "other.csv" in other.csv
    assert name not in other.csv
    svc.parse(req("other.csv", data, use_cache=True))
    assert "job.cached" in events.names()


class _Torn(MemoryArtifactStore):
    """Fails the writes named in ``broken``; ``discard`` can be missing, as the port allows."""

    broken: tuple[str, ...] = ()

    def save_bytes(self, job_id, name, data):
        if name in self.broken and b'"failed"' not in data:
            raise OSError("disk full")
        return super().save_bytes(job_id, name, data)


class _TornNoDiscard(_Torn):
    discard = None  # type: ignore[assignment]


@pytest.mark.req("REQ-07")
@pytest.mark.parametrize("store_class", [_Torn, _TornNoDiscard])
@pytest.mark.parametrize("broken", ["parsed.csv", "report.json", "metadata.json"])
def test_a_rerun_that_could_not_finish_its_outputs_is_never_a_hit(store_class, broken):
    svc, _, events = service()
    store = svc.store = store_class()
    name, data = hb_csv()
    svc.parse(req(name, data))
    store.broken = (broken,)
    torn = svc.parse(req(name, data))
    assert torn.metadata.error_code == "storage_error"
    store.broken = ()
    again = svc.parse(req(name, data, use_cache=True))
    assert "job.cached" not in events.names()
    assert again.metadata.status == "ok"


@pytest.mark.req("REQ-07")
def test_a_rerun_that_could_not_mark_the_job_leaves_the_earlier_run_whole():
    svc, _, events = service()
    store = svc.store = MemoryArtifactStore()
    first = svc.parse(req(*hb_csv()))
    before = dict(store.files)

    def full(*_args):
        raise OSError("disk full")

    store.save_bytes = full  # type: ignore[method-assign]
    assert svc.parse(req(*hb_csv())).metadata.error_code == "storage_error"
    assert store.files == before
    hit = svc.parse(req(*hb_csv(), use_cache=True))
    assert "job.cached" in events.names()
    assert hit.metadata.run_id == first.metadata.run_id


@pytest.mark.req("REQ-07")
def test_a_rerun_that_writes_while_the_cache_reads_is_a_miss():
    class Racing(MemoryArtifactStore):
        raced = False

        def load_text(self, job_id, name):
            """It simulates another process that writes a new report and metadata first; the csv
            follows later.
            """
            if name == "report.json" and not self.raced:
                self.raced = True
                _edit_meta(self, job_id, '"run_id": "', '"run_id": "x')
            return super().load_text(job_id, name)

    svc, _, events = service()
    svc.store = Racing()
    svc.parse(req(*hb_csv()))
    svc.parse(req(*hb_csv(), use_cache=True))
    assert "job.cached" not in events.names()


@pytest.mark.req("REQ-07")
def test_a_run_with_expected_rows_bypasses_the_cache():
    svc, _, events = service()
    first = svc.parse(req(*hb_csv()))
    scored = svc.parse(req(*hb_csv(), use_cache=True, expected_csv_text=first.csv))
    assert "job.cached" not in events.names()
    assert scored.metadata.quality.accuracy == 1.0
