"""``inspect`` uses a light read (no pdfplumber, no image decode) and stays within its 25 ms budget, while
giving the same answer as inspecting the full read; alias matching is exact-first with a bounded typo check."""

from __future__ import annotations

import os
import statistics
import sys
import time
from pathlib import Path

import pytest

from adapters.banks.toml_registry import TomlBankRegistry
from adapters.readers import FileReader
from application.inspect import inspect_document
from application.ports import ReadResult
from domain.mapping import alias_mapping, edit_distance, within_edit_distance

DATA = Path(__file__).parent / "corpus"
FIXTURES = sorted(
    p for p in DATA.iterdir() if ".truth" not in p.name and p.name not in ("MANIFEST.json", "protected.pdf")
)
BUDGET_MS = 25.0
TIMED = [
    "eurobank_debit_credit.csv",
    "direction_tab.txt",
    "statement.xlsx",
    "hb_export.csv",
    "photo_800px.jpg",
    "digital.pdf",
    "mixed_digital_scan.pdf",
    "scan_150dpi.pdf",
]


class FullRead:
    """The reader as ``parse`` uses it: the full read, whatever ``inspect`` asks for."""

    def __init__(self) -> None:
        self.reader = FileReader()

    def read(self, data: bytes, filename: str, *, pages: str | None = None, preview: bool = False) -> ReadResult:
        return self.reader.read(data, filename, pages=pages)

    def render_page(self, *args, **kwargs):  # type: ignore[no-untyped-def]
        return self.reader.render_page(*args, **kwargs)


@pytest.mark.req("REQ-27")
@pytest.mark.parametrize("path", FIXTURES, ids=lambda p: p.name)
def test_light_inspect_matches_inspecting_the_full_read(path: Path):
    banks = TomlBankRegistry()
    data = path.read_bytes()
    light = inspect_document(FileReader(), banks, data, path.name)
    full = inspect_document(FullRead(), banks, data, path.name)  # type: ignore[arg-type]
    assert light == full


@pytest.mark.req("REQ-27")
def test_preview_read_of_a_pdf_skips_pdfplumber(monkeypatch: pytest.MonkeyPatch):
    import pdfplumber

    def boom(*_a, **_k):  # type: ignore[no-untyped-def]
        raise AssertionError("pdfplumber used by a preview read")

    monkeypatch.setattr(pdfplumber, "open", boom)
    data = (DATA / "digital.pdf").read_bytes()
    read = FileReader().read(data, "x.pdf", preview=True)
    assert read.pages
    assert [img.number for img in read.images] == list(range(1, read.pages + 1))
    assert all(img.text_layer and img.tables for img in read.images)
    assert all(img.image_png == b"" for img in read.images)


@pytest.mark.req("REQ-27")
def test_preview_read_of_a_photo_does_not_decode_it(monkeypatch: pytest.MonkeyPatch):
    import adapters.readers as readers

    def boom(*_a, **_k):  # type: ignore[no-untyped-def]
        raise AssertionError("image decoded by a preview read")

    monkeypatch.setattr(readers, "to_png", boom)
    read = FileReader().read((DATA / "photo_800px.jpg").read_bytes(), "p.jpg", preview=True)
    assert read.file_type == "image"
    assert read.pages == 1
    assert [(img.number, img.image_png) for img in read.images] == [(1, b"")]


@pytest.mark.req("REQ-13")
def test_preview_read_of_a_broken_image_is_still_unsupported():
    from domain.errors import UnsupportedFile

    data = (DATA / "photo_800px.jpg").read_bytes()
    with pytest.raises(UnsupportedFile):
        FileReader().read(data[:64] + b"\x00" * 64, "p.jpg", preview=True)


@pytest.mark.req("REQ-27")
@pytest.mark.timing
@pytest.mark.skipif(bool(os.environ.get("OCR_READER_SKIP_TIMING")), reason="timing checks disabled")
@pytest.mark.parametrize("name", TIMED)
def test_inspect_stays_within_its_time_budget(name: str):
    """Median of 7 runs after one warm-up (imports). The alias caches are emptied before each run, as for a new
    file. Under coverage tracing the pure-Python parts run slower, so the bound is doubled there.
    Achieved on the dev machine: 1-7 ms for CSV/TXT/XLSX, 7-11 ms for 2-3 page digital PDFs, < 1 ms photos."""
    from domain import mapping

    banks, reader = TomlBankRegistry(), FileReader()
    data = (DATA / name).read_bytes()
    inspect_document(reader, banks, data, name)  # warm imports
    runs = []
    for _ in range(7):
        mapping._alias_targets.cache_clear()
        mapping._typo_keys.cache_clear()
        start = time.perf_counter()
        inspect_document(reader, banks, data, name)
        runs.append((time.perf_counter() - start) * 1000)
    traced = sys.gettrace() is not None or "coverage" in sys.modules
    assert statistics.median(runs) < BUDGET_MS * (2 if traced else 1)


# ------------------------------------------------------------------ alias matching


EDIT_STRINGS = ["", "a", "abc", "abcde", "abdce", "bcd", "é1 a", "abcdeé1 abcd", "abcdeé1 ", "xyz", "abcdeé1 abcdx"]


@pytest.mark.req("REQ-27")
@pytest.mark.parametrize("k", [0, 1, 2, 3])
@pytest.mark.parametrize("a", EDIT_STRINGS)
@pytest.mark.parametrize("b", EDIT_STRINGS)
def test_bounded_edit_distance_agrees_with_the_full_one(a: str, b: str, k: int):
    assert within_edit_distance(a, b, k) == (edit_distance(a, b) <= k)


@pytest.mark.req("REQ-27")
def test_alias_mapping_is_cached_but_returns_fresh_objects():
    header = ["Date", "Description", "Money out", "Money in", "Balance", "Currency"]
    first = alias_mapping(header)
    assert first is not None
    first.targets[0] = "ignore"
    second = alias_mapping(header)
    assert second is not None
    assert second.targets[0] == "booking_date"
    assert second is not first
