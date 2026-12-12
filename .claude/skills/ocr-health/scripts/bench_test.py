"""bench.py: times model-free fixtures and fails a file whose median is over budget."""

from __future__ import annotations

import importlib.util
import shutil
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location("bench", Path(__file__).resolve().parent / "bench.py")
assert spec
assert spec.loader
bench = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bench)


@pytest.fixture
def corpus(tmp_path: Path) -> Path:
    src = bench.ROOT / "tests" / "corpus"
    for name in ("hb_export.csv", "hb_export.csv.truth.csv"):
        shutil.copy(src / name, tmp_path / name)
    shutil.copy(src / "hb_export.csv", tmp_path / "no_truth.csv")  # no truth file: skipped
    return tmp_path


@pytest.mark.req("REQ-27")
def test_fixture_within_budget_passes(corpus: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert bench.main(["--dir", str(corpus), "--runs", "1", "--budget-ms", "5000"]) == 0
    out = capsys.readouterr().out
    assert "hb_export.csv median_ms=" in out
    assert "status=ok" in out
    assert "no_truth.csv" not in out


@pytest.mark.req("REQ-27")
def test_fixture_over_budget_fails(corpus: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert bench.main(["--dir", str(corpus), "--runs", "1", "--budget-ms", "0.0001"]) == 1
    assert "OVER" in capsys.readouterr().out


@pytest.mark.req("REQ-27")
def test_model_inputs_are_skipped(tmp_path: Path) -> None:
    for name in ("a.pdf", "a.pdf.truth.csv", "b.jpg", "b.jpg.truth.csv"):
        (tmp_path / name).write_bytes(b"")
    assert bench.fixtures(tmp_path) == []


@pytest.mark.req("REQ-27")
@pytest.mark.timing
def test_corpus_parses_within_budget(capsys: pytest.CaptureFixture[str]) -> None:
    assert bench.main(["--runs", "3"]) == 0, capsys.readouterr().out
