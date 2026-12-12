"""The model e2e harness reports crashed and failed runs as failed, one worker, no gate lowered."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location("e2e_conftest", Path(__file__).parent / "e2e" / "conftest.py")
assert spec is not None
assert spec.loader is not None
conf = importlib.util.module_from_spec(spec)
spec.loader.exec_module(conf)


def run(status, error=None):
    return {"file": "a.png", "status": status, "error": error, "rows_exact": 0, "rows_expected": 5,
            "row_accuracy": 0.0, "cell_accuracy": None, "seconds": 0.0, "degraded": False}  # fmt: skip


@pytest.mark.req("REQ-12")
def test_one_worker():
    assert conf.MAX_WORKERS == 1


@pytest.mark.req("REQ-12")
def test_crashed_run_is_failed_with_stderr_and_still_fails_tests():
    r = run("error", "uv: build failed")
    assert conf.run_failed(r)
    assert conf.silent_error(r)
    assert conf.report_flag(r) == "failed: uv: build failed"


@pytest.mark.req("REQ-12")
def test_ok_wrong_row_stays_silent_error():
    r = {**run("ok"), "rows_exact": 4}
    assert not conf.run_failed(r)
    assert conf.report_flag(r) == "YES"
