"""drift.py: every check passes on this repo, and each check fails when its expectation is broken."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location("drift", Path(__file__).resolve().parent / "drift.py")
assert spec
assert spec.loader
drift = importlib.util.module_from_spec(spec)
spec.loader.exec_module(drift)


@pytest.mark.req("REQ-28")
def test_repo_matches_the_idea(capsys: pytest.CaptureFixture[str]) -> None:
    assert drift.main([]) == 0
    out = capsys.readouterr().out
    assert out.count("PASS ") == len(drift.CHECKS)
    assert out.rstrip().endswith(f"0 failed of {len(drift.CHECKS)}")


@pytest.mark.req("REQ-28")
def test_only_runs_the_named_check(capsys: pytest.CaptureFixture[str]) -> None:
    assert drift.main(["--only", "m1-budget"]) == 0
    assert capsys.readouterr().out.splitlines()[0].startswith("PASS m1-budget num_ctx=8192")


@pytest.mark.req("REQ-28")
def test_changed_budget_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(drift.M1_BUDGET, "num_ctx", 4096)
    ok, detail = drift.check_m1_budget()
    assert not ok
    assert "expected" in detail


@pytest.mark.req("REQ-28")
def test_new_runtime_dependency_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(drift, "RUNTIME_DEPS", drift.RUNTIME_DEPS - {"rich"})
    ok, detail = drift.check_runtime_deps()
    assert not ok
    assert "added=['rich']" in detail


@pytest.mark.req("REQ-28")
def test_model_import_in_a_deterministic_reader_fails(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    readers = tmp_path / "adapters" / "readers"
    readers.mkdir(parents=True)
    for name in drift.MODEL_FREE_READERS:
        (readers / name).write_text("import re\n")
    (readers / "ofx.py").write_text("from adapters.models import make_client\n")
    monkeypatch.setattr(drift, "SRC", tmp_path)
    ok, detail = drift.check_model_free_readers()
    assert not ok
    assert "ofx.py imports adapters.models" in detail


@pytest.mark.req("REQ-28")
def test_dep_name_strips_versions_and_extras() -> None:
    assert drift.dep_name("uvicorn[standard]>=0.34.0") == "uvicorn"
    assert drift.dep_name("Pillow>=13") == "pillow"
