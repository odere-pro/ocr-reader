"""The committed corpus in tests/corpus stays small and every file has its truth CSV."""

from pathlib import Path

import pytest

from .corpus_files import CORPUS

MAX_BYTES = 6 * 1024 * 1024


def _files(root: Path) -> dict[str, bytes]:
    return {p.name: p.read_bytes() for p in sorted(root.iterdir()) if p.is_file()}


@pytest.mark.req("REQ-29")
def test_corpus_size_within_budget() -> None:
    total = sum(len(data) for data in _files(CORPUS).values())
    assert 0 < total <= MAX_BYTES, f"corpus is {total} bytes (max {MAX_BYTES})"


@pytest.mark.req("REQ-29")
def test_every_corpus_file_has_truth_except_protected() -> None:
    names = _files(CORPUS)
    data_files = [n for n in names if not n.endswith(".truth.csv") and n != "MANIFEST.json"]
    missing = [n for n in data_files if f"{n}.truth.csv" not in names]
    assert missing == ["protected.pdf"]
