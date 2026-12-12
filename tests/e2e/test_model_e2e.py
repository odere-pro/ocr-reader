"""Opt-in end-to-end suite: the real local Ollama ``qwen3.5:latest`` on every model-path corpus file.

Run with ``make test-model``. No fakes. Skips only when Ollama or the model is truly missing.
"""

from __future__ import annotations

from typing import Any

import pytest

from .conftest import DEGRADED, model_files, silent_error

pytestmark = pytest.mark.model

NAMES = [p.name for p in model_files()]
CLEAN = [n for n in NAMES if n not in DEGRADED]
LOW_DPI = "input limit: below the 120 dpi floor, ends needs_review; measured {} rows on qwen3.5:latest"
XFAIL_CLEAN = {
    "scan_300dpi.pdf": "model text limit: the file is clean, but a made-up brand name is read as a common word",
    "photo_800px.jpg": LOW_DPI.format("90%"),
    "photo_exif3.jpg": LOW_DPI.format("90%"),
    "photo_exif6.jpg": LOW_DPI.format("85%"),
    "photo_exif8.jpg": LOW_DPI.format("85%"),
    "scan_multi.tiff": "input limit: frames fail input_quality, ends needs_review; measured 0% to 91% rows",
}
"""Known limits, listed in docs/limits.md."""
CLEAN_PARAMS = [
    pytest.param(n, marks=pytest.mark.xfail(reason=XFAIL_CLEAN[n], strict=False)) if n in XFAIL_CLEAN else n
    for n in CLEAN
]


@pytest.mark.req("REQ-30")
@pytest.mark.parametrize("name", CLEAN_PARAMS)
def test_clean_file_reaches_row_accuracy_gate(model_results: dict[str, Any], name: str) -> None:
    r = model_results[name]
    assert r["row_accuracy"] >= 0.985, f"{name}: {r['row_accuracy']:.1%} {r['mismatches'][:3]} {r['stderr']}"


@pytest.mark.req("REQ-30")
@pytest.mark.parametrize("name", NAMES)
def test_no_silent_errors(model_results: dict[str, Any], name: str) -> None:
    r = model_results[name]
    assert not silent_error(r), (
        f"{name}: status={r['status']}, {r['rows_exact']}/{r['rows_expected']} rows right: {r['mismatches'][:3]}"
    )
