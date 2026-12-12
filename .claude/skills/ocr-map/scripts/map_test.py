"""map.py: the module tree by package, layer filter and symbol search."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location("ocr_map", Path(__file__).resolve().parent / "map.py")
assert spec
assert spec.loader
ocr_map = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ocr_map)


@pytest.mark.req("REQ-31")
def test_tree_groups_modules_by_package(capsys: pytest.CaptureFixture[str]) -> None:
    assert ocr_map.main([]) == 0
    out = capsys.readouterr().out
    assert "## adapters/readers" in out
    assert "## domain" in out
    assert "wiring.py" in out


@pytest.mark.req("REQ-31")
def test_layer_filter_keeps_only_that_prefix(capsys: pytest.CaptureFixture[str]) -> None:
    assert ocr_map.main(["tree", "--layer", "adapters/readers"]) == 0
    out = capsys.readouterr().out
    assert "camt053.py" in out
    assert "## domain" not in out


@pytest.mark.req("REQ-31")
def test_symbols_finds_the_composition_root(capsys: pytest.CaptureFixture[str]) -> None:
    assert ocr_map.main(["symbols", "build_service"]) == 0
    assert "src/wiring.py:" in capsys.readouterr().out


@pytest.mark.req("REQ-31")
def test_symbols_with_tests_searches_tests(capsys: pytest.CaptureFixture[str]) -> None:
    assert ocr_map.main(["symbols", "corpus_file", "--tests"]) == 0
    assert "tests/corpus_files.py:" in capsys.readouterr().out


@pytest.mark.req("REQ-31")
def test_unknown_symbol_exits_1(capsys: pytest.CaptureFixture[str]) -> None:
    assert ocr_map.main(["symbols", "no_such_symbol_xyz"]) == 1
    assert "No symbol matches" in capsys.readouterr().out
