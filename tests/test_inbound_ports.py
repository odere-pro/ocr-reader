"""Inspect / validate_csv / get_run / get_job_rows, typed error mapping, interface + trace_id in metadata."""

from __future__ import annotations

import ast
import json
from pathlib import Path
from typing import Any, get_args

import pytest
from pydantic import ValidationError

from application.ports import (
    GetRunMetadata,
    InspectResult,
    InspectStatement,
    PageSlice,
    ParseOptions,
    ParseRequest,
    ValidateStatement,
)
from domain import errors as E
from domain.report import Quality

from .test_use_case import FakeLLM, FakeOCR, hb_csv, req, service

PIPELINE = Path(__file__).parents[1] / "src" / "application" / "pipeline.py"


def no_model_service() -> tuple[Any, FakeOCR, FakeLLM]:
    ocr, llm = FakeOCR(["| a |"]), FakeLLM([{}])
    svc, _, _ = service(ocr, llm)
    return svc, ocr, llm


# ------------------------------------------------------------------ typed error taxonomy


@pytest.mark.req("REQ-13")
def test_every_error_code_has_one_mapping():
    codes = set(get_args(E.ErrorCode))
    assert codes == set(E.ERROR_SPECS)
    for code, spec in E.ERROR_SPECS.items():
        assert spec.exit_code != 0, code
        assert 400 <= spec.http_status < 600, code
        assert spec.hint, code
    http = {c: E.ERROR_SPECS[c].http_status for c in codes}
    assert http["empty_file"] == 400
    assert http["file_too_large"] == 413
    assert http["unsupported_file"] == 415
    assert http["no_table_found"] == http["mapping_failed"] == http["ocr_failed"] == 422
    assert http["model_unavailable"] == 503
    assert http["timeout"] == 504
    assert http["model_error"] == 502
    assert E.ERROR_SPECS["model_unavailable"].retry_after_s == 5


@pytest.mark.req("REQ-13")
def test_error_objects_carry_their_mapping():
    exc = E.UnsupportedFile("nope")
    assert exc.spec is E.ERROR_SPECS["unsupported_file"]
    assert exc.to_dict() == {
        "code": "unsupported_file",
        "message": "nope",
        "hint": E.ERROR_SPECS["unsupported_file"].hint,
        "retryable": False,
    }
    assert E.spec_for("no-such-code") is E.ERROR_SPECS["internal"]
    assert E.spec_for(None) is E.ERROR_SPECS["internal"]


@pytest.mark.req("REQ-13")
def test_classify_turns_any_exception_into_a_typed_error():
    assert isinstance(E.classify(RuntimeError("x")), E.InternalError)
    assert E.classify(RuntimeError("x")).code == "internal"
    assert "RuntimeError" in str(E.classify(RuntimeError("x")))
    assert E.classify(TimeoutError()).code == "timeout"
    typed = E.NoTableFound("t")
    assert E.classify(typed) is typed


@pytest.mark.req("REQ-28")
def test_pipeline_stays_under_the_line_cap():
    assert len(PIPELINE.read_text(encoding="utf-8").splitlines()) <= 350


@pytest.mark.req("REQ-13")
def test_pipeline_has_no_broad_except_outside_its_boundaries():
    """Only the job boundary in ``parse`` and the analytics sink may catch ``Exception``; the rest are typed."""
    modules = (PIPELINE, PIPELINE.with_name("stage_export.py"))
    broad: list[str] = []
    for fn in (node for path in modules for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))):
        if isinstance(fn, ast.FunctionDef):
            for node in ast.walk(fn):
                if (
                    isinstance(node, ast.ExceptHandler)
                    and isinstance(node.type, ast.Name)
                    and node.type.id in ("Exception", "BaseException")
                ):
                    broad.append(fn.name)
    assert sorted(broad) == ["_record", "parse"]


@pytest.mark.req("REQ-13")
def test_storage_failure_is_a_typed_storage_error():
    from adapters.store.memory import MemoryArtifactStore

    class FullDisk(MemoryArtifactStore):
        def save_text(self, job_id, name, text):
            raise OSError(28, "No space left on device")

    svc, _, _ = service()
    svc.store = FullDisk()
    r = svc.parse(req(*hb_csv()))
    assert r.metadata.status == "failed"
    assert r.metadata.error_code == "storage_error"
    assert len(r.report.transactions) > 0  # the in-memory result is kept


# ------------------------------------------------------------------ inspect


@pytest.mark.req("REQ-15")
def test_inspect_reads_format_bank_and_header_without_model_calls():
    svc, ocr, llm = no_model_service()
    assert isinstance(svc, InspectStatement)
    name, data = hb_csv()
    r = svc.inspect(data, name)
    assert isinstance(r, InspectResult)
    assert (r.file_type, r.delimiter, r.encoding) == ("csv", ";", "utf-8")
    assert r.size_bytes == len(data)
    assert len(r.sha256) == 64
    assert r.bank.name == "Handelsbanken"
    assert r.bank.method == "rule"
    assert r.header[:4] == ["Reskontradatum", "Transaktionsdatum", "Text", "Belopp"]
    assert r.tables >= 1
    assert r.data_rows > 0
    assert ocr.calls == []
    assert llm.calls == []


@pytest.mark.req("REQ-13")
def test_inspect_raises_typed_errors():
    svc, _, _ = no_model_service()
    with pytest.raises(E.EmptyFile):
        svc.inspect(b"", "x.csv")
    with pytest.raises(E.UnsupportedFile):
        svc.inspect(b"\x00\x01\x02\x03binary" * 10, "x.bin")


@pytest.mark.req("REQ-15")
def test_inspect_without_a_table_has_no_header():
    svc, _, _ = no_model_service()
    r = svc.inspect(b"Hello\nno numbers here\n", "note.txt")
    assert r.header == []
    assert r.data_rows == 0


# ------------------------------------------------------------------ validate_csv


@pytest.mark.req("REQ-15")
def test_validate_csv_checks_balance_chain_without_model_calls():
    svc, ocr, llm = no_model_service()
    assert isinstance(svc, ValidateStatement)
    parser: Any = svc
    good = parser.parse(req(*hb_csv())).csv
    q = svc.validate_csv(good)
    assert isinstance(q, Quality)
    assert q.data_verified
    assert q.rows > 0
    assert q.balance_check.pass_rate == 1.0
    assert q.review_reasons == []

    lines = good.splitlines()
    cells = lines[3].split(",")
    amount_col = lines[0].split(",").index("amount")
    cells[amount_col] = str(float(cells[amount_col]) + 1)
    lines[3] = ",".join(cells)
    bad = svc.validate_csv("\n".join(lines) + "\n")
    assert not bad.data_verified
    assert bad.balance_check.breaks > 0
    assert "balance_chain" in " ".join(bad.review_reasons)
    assert ocr.calls == []
    assert llm.calls == []


@pytest.mark.req("REQ-15")
def test_validate_csv_accepts_bank_header_csv_and_rejects_junk():
    svc, _, _ = no_model_service()
    _, data = hb_csv()
    assert svc.validate_csv(data.decode("utf-8")).data_verified
    with pytest.raises(E.EmptyFile):
        svc.validate_csv("")
    with pytest.raises(E.NoTableFound):
        svc.validate_csv("just,some\ncolumns,here\n")


# ------------------------------------------------------------------ get_job_rows / get_run


@pytest.mark.req("REQ-15")
def test_get_job_rows_pages_the_stored_report():
    svc, _, _ = service()
    assert isinstance(svc, GetRunMetadata)
    result = svc.parse(req(*hb_csv()))
    total = len(result.report.transactions)
    page = svc.get_job_rows(result.job_id, offset=5, limit=10)
    assert isinstance(page, PageSlice)
    assert (page.job_id, page.offset, page.limit, page.total) == (result.job_id, 5, 10, total)
    assert page.items == result.report.transactions[5:15]
    tail = svc.get_job_rows(result.job_id, offset=total - 2, limit=10)
    assert tail is not None
    assert len(tail.items) == 2
    assert svc.get_job_rows("0" * 16) is None
    for bad in ({"offset": -1}, {"limit": 0}, {"limit": 100_000}):
        with pytest.raises(E.InvalidRequest):
            svc.get_job_rows(result.job_id, **bad)
    with pytest.raises(E.InvalidRequest):
        svc.get_job_rows("../../etc")


@pytest.mark.req("REQ-15")
def test_get_run_uses_the_run_lookup_port():
    svc, store, _ = service()
    r = svc.parse(req(*hb_csv()))
    assert svc.get_run(r.metadata.run_id) is None  # no run lookup wired

    class Runs:
        def get_run(self, run_id: str) -> dict[str, Any] | None:
            return next((m for m in store.runs if m["run_id"] == run_id), None)

    svc.runs = Runs()
    got = svc.get_run(r.metadata.run_id)
    assert got is not None
    assert got["run_id"] == r.metadata.run_id
    assert "agent_actions" in got
    assert svc.get_run("nope") is None


@pytest.mark.req("REQ-15")
def test_wired_service_reads_runs_back_from_sqlite(tmp_path):
    from wiring import ReaderConfig, build_service

    cfg = ReaderConfig(out_dir=tmp_path, recipes_dir=tmp_path / "recipes", verify_model_server=False)
    with build_service(cfg, ocr=FakeOCR(["| a |"]), llm=FakeLLM([{}])) as svc:
        r = svc.parse(ParseRequest(data=hb_csv()[1], filename="hb.csv", interface="api", trace_id="t-42"))
        got = svc.get_run(r.metadata.run_id)
        assert got is not None
        assert got["run_id"] == r.metadata.run_id
        assert got["interface"] == "api"
        assert got["trace_id"] == "t-42"
        assert svc.get_run("0" * 16) is None
        page = svc.get_job_rows(r.job_id, limit=3)
        assert page is not None
        assert len(page.items) == 3


# ------------------------------------------------------------------ interface + trace_id


@pytest.mark.req("REQ-15")
def test_interface_and_trace_id_reach_metadata_not_the_job_id():
    svc, store, _ = service()
    name, data = hb_csv()
    plain = svc.parse(req(name, data))
    traced = svc.parse(ParseRequest(data=data, filename=name, interface="mcp", trace_id="00-abc-def-01"))
    assert plain.metadata.interface is None
    assert plain.metadata.trace_id
    assert plain.metadata.trace_id != traced.metadata.trace_id
    assert traced.metadata.interface == "mcp"
    assert traced.metadata.trace_id == "00-abc-def-01"
    assert traced.job_id == plain.job_id  # caller context is not part of the idempotency key
    loaded = store.load_text(traced.job_id, "metadata.json")
    assert loaded is not None
    stored = json.loads(loaded[0])
    assert stored["interface"] == "mcp"
    assert stored["trace_id"] == "00-abc-def-01"
    assert store.runs[-1]["trace_id"] == "00-abc-def-01"


@pytest.mark.req("REQ-15")
def test_failed_run_keeps_interface_and_trace_id():
    svc, _, _ = service()
    r = svc.parse(ParseRequest(data=b"", filename="empty.csv", interface="cli", trace_id="t-1"))
    assert r.metadata.status == "failed"
    assert r.metadata.error_code == "empty_file"
    assert (r.metadata.interface, r.metadata.trace_id) == ("cli", "t-1")


@pytest.mark.req("REQ-15")
@pytest.mark.parametrize("bad", [{"trace_id": "a\nb"}, {"trace_id": "x" * 300}, {"interface": "Bad Name!"}])
def test_caller_context_is_validated(bad):
    with pytest.raises(ValidationError):
        ParseRequest(data=b"x", filename="a.csv", options=ParseOptions(), **bad)
