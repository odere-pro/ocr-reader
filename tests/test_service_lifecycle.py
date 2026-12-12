"""Service lifecycle (close, context manager, cached default), one shared HTTP pool, use_cache, atomic writes."""

from __future__ import annotations

import sqlite3
import stat
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import httpx
import pytest

import ocr_reader
from adapters.store import fs as fs_module
from adapters.store.fs import FsArtifactStore
from adapters.store.memory import MemoryArtifactStore
from domain.errors import ConfigurationError
from ocr_reader import ReaderConfig, build_service

from .test_use_case import hb_csv, req, service


def _cfg(tmp_path: Path, **kw: Any) -> ReaderConfig:
    # provider "openai": version() makes no HTTP call, so building and parsing CSV needs no model server
    base = {"provider": "openai", "out_dir": tmp_path / "out", "recipes_dir": tmp_path / "recipes",
            "verify_model_server": False}  # fmt: skip
    return ReaderConfig(**(base | kw))


def _db_closed(conn: sqlite3.Connection) -> bool:
    try:
        conn.execute("SELECT 1")
    except sqlite3.ProgrammingError:
        return True
    return False


# ------------------------------------------------------------------ close + context manager


@pytest.mark.req("REQ-15")
def test_close_releases_http_pool_and_run_store(tmp_path):
    svc = build_service(_cfg(tmp_path))
    vision, runs = cast(Any, svc.ocr).provider, cast(Any, svc.recorder)
    svc.close()
    assert vision._client.is_closed
    assert _db_closed(runs._conn)
    svc.close()  # idempotent
    with pytest.raises(ConfigurationError):
        svc.parse(req(*hb_csv()))


@pytest.mark.req("REQ-15")
def test_service_is_a_context_manager(tmp_path):
    with build_service(_cfg(tmp_path)) as svc:
        assert svc.parse(req(*hb_csv())).ok
        runs = cast(Any, svc.recorder)
    assert _db_closed(runs._conn)


@pytest.mark.req("REQ-15")
def test_close_leaves_injected_adapters_alone(tmp_path):
    svc, store, _ = service()
    svc.close()  # nothing wired by build_service: nothing to close, no error
    assert store.runs == []


# ------------------------------------------------------------------ one HTTP pool, per-request timeouts


@pytest.mark.req("REQ-15")
def test_vision_and_text_share_one_client_with_own_timeouts(tmp_path):
    cfg = _cfg(tmp_path, model_timeout_s=120.0, text_timeout_s=45.0)
    seen: list[float | None] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/show":
            return httpx.Response(200, json={})
        seen.append(request.extensions["timeout"]["read"])
        body = {"choices": [{"message": {"content": '{"ok": true}'}, "finish_reason": "stop"}]}
        return httpx.Response(200, json=body)

    with build_service(cfg) as svc:
        vision, text = cast(Any, svc.ocr).provider, cast(Any, svc.llm).provider
        assert vision is not text  # different request options (max_tokens) ...
        pools = {id(getattr(p._client, "shared", p._client)) for p in (vision, text)}
        assert len(pools) == 1  # ... but one connection pool
        vision._client._transport = httpx.MockTransport(handler)
        vision.vision(model="m", prompt="p", image_png=b"x")
        text.complete_json(model="m", system="s", prompt="p", schema={})
    assert seen == [120.0, 45.0]
    assert vision._client.is_closed


# ------------------------------------------------------------------ cached default service


@pytest.mark.req("REQ-15")
def test_parse_statement_builds_the_default_service_once_and_closes_at_exit(tmp_path, monkeypatch):
    built: list[Any] = []
    hooks: list[Any] = []
    real_build = ocr_reader.build_service

    def counting_build(config=None, **kw):
        svc = real_build(config, **kw)
        built.append(svc)
        return svc

    monkeypatch.setattr(ocr_reader, "build_service", counting_build)
    # patch only ocr_reader's own name for atexit: patching atexit.register itself also catches
    # registrations by other libraries in the same worker (the flaky len(hooks) == 1 check)
    monkeypatch.setattr(ocr_reader, "atexit", SimpleNamespace(register=hooks.append))
    monkeypatch.setattr(ocr_reader, "_default_services", {})
    monkeypatch.setattr(ocr_reader, "_atexit_registered", False)
    cfg = _cfg(tmp_path)
    name, data = hb_csv()
    a = ocr_reader.parse_statement(data, filename=name, config=cfg)
    b = ocr_reader.parse_statement(data, filename=name, config=cfg)
    assert a.ok
    assert b.ok
    assert len(built) == 1
    other = _cfg(tmp_path / "other")
    ocr_reader.parse_statement(data, filename=name, config=other)
    assert len(built) == 2
    assert len(hooks) == 1
    hooks[0]()  # what atexit runs
    assert all(_db_closed(s.recorder._conn) for s in built)
    assert ocr_reader._default_services == {}


@pytest.mark.req("REQ-15")
def test_parse_statement_records_interface_library(tmp_path):
    name, data = hb_csv()
    result = ocr_reader.parse_statement(data, filename=name, config=_cfg(tmp_path / "lib"))
    assert result.metadata.interface == "library"


# ------------------------------------------------------------------ use_cache (find_job)


@pytest.mark.req("REQ-15")
def test_use_cache_returns_stored_report_without_a_new_run():
    svc, store, events = service()
    first = svc.parse(req(*hb_csv()))
    runs = len(store.runs)
    cached = svc.parse(req(*hb_csv(), use_cache=True))
    assert cached.job_id == first.job_id
    assert cached.metadata.run_id == first.metadata.run_id  # the stored metadata.json, not a new run
    assert cached.report == first.report
    assert cached.csv == first.csv
    assert len(store.runs) == runs
    assert "job.cached" in events.names()


@pytest.mark.req("REQ-15")
def test_use_cache_does_not_change_the_job_id():
    svc, _, _ = service()
    assert svc.parse(req(*hb_csv())).job_id == svc.parse(req(*hb_csv(), use_cache=True)).job_id


@pytest.mark.req("REQ-15")
def test_use_cache_miss_and_failed_runs_parse_again():
    svc, store, _ = service()
    miss = svc.parse(req(*hb_csv(), use_cache=True))
    assert miss.ok
    assert len(store.runs) == 1
    meta = store.files[f"{miss.job_id}/metadata.json"].decode().replace('"status": "ok"', '"status": "failed"')
    store.files[f"{miss.job_id}/metadata.json"] = meta.encode()
    again = svc.parse(req(*hb_csv(), use_cache=True))
    assert again.metadata.run_id != miss.metadata.run_id
    assert len(store.runs) == 2


@pytest.mark.req("REQ-15")
def test_use_cache_with_fs_store(tmp_path):
    svc, _, _ = service()
    svc.store = FsArtifactStore(tmp_path)
    first = svc.parse(req(*hb_csv()))
    cached = svc.parse(req(*hb_csv(), use_cache=True))
    assert cached.metadata.run_id == first.metadata.run_id
    assert cached.artifacts["csv"] == first.artifacts["csv"]


@pytest.mark.req("REQ-15")
def test_stores_load_text():
    mem = MemoryArtifactStore()
    mem.save_text("job", "report.json", "{}")
    assert mem.load_text("job", "report.json") == ("{}", "memory://job/report.json")
    assert mem.load_text("job", "nope") is None


# ------------------------------------------------------------------ atomic writes, same job layout


@pytest.mark.req("REQ-15")
def test_fs_store_writes_via_temp_file_and_replace(tmp_path, monkeypatch):
    calls: list[tuple[str, str]] = []
    real_replace = fs_module.os.replace

    def spy(src, dst):
        calls.append((str(src), str(dst)))
        real_replace(src, dst)

    monkeypatch.setattr(fs_module.os, "replace", spy)
    store = FsArtifactStore(tmp_path)
    path = Path(store.save_text("job1", "debug/page-001.md", "hello"))
    assert path == tmp_path / "job1" / "debug" / "page-001.md"  # layout read by `cli rebuild` / ReplayOCR
    assert path.read_text() == "hello"
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert len(calls) == 1
    assert calls[0][1] == str(path)
    assert Path(calls[0][0]).parent == path.parent
    assert sorted(p.name for p in path.parent.iterdir()) == ["page-001.md"]  # no temp file left
    assert Path(store.save_bytes("job1", "raw/st.pdf", b"%PDF")) == tmp_path / "job1" / "raw" / "st.pdf"


@pytest.mark.req("REQ-15")
def test_fs_store_failed_write_keeps_old_file_and_no_temp(tmp_path, monkeypatch):
    store = FsArtifactStore(tmp_path)
    path = Path(store.save_text("job1", "report.json", "old"))

    def boom(src, dst):
        raise OSError("disk full")

    monkeypatch.setattr(fs_module.os, "replace", boom)
    with pytest.raises(OSError, match="disk full"):
        store.save_text("job1", "report.json", "new")
    assert path.read_text() == "old"
    assert sorted(p.name for p in path.parent.iterdir()) == ["report.json"]
    assert store.load_text("job1", "report.json") == ("old", str(path))
    assert store.load_text("job1", "x.json") is None
