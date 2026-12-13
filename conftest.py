from __future__ import annotations

from pathlib import Path

import pytest

from tests.fakes import PDF_DIR, FakeProvider


@pytest.fixture
def digital_pdf(tmp_path: Path) -> Path:
    path = tmp_path / "statement.pdf"
    path.write_bytes((PDF_DIR / "digital.pdf").read_bytes())
    return path


@pytest.fixture
def scanned_pdf(tmp_path: Path) -> Path:
    path = tmp_path / "statement_scan.pdf"
    path.write_bytes((PDF_DIR / "scanned.pdf").read_bytes())
    return path


@pytest.fixture
def fake_provider() -> FakeProvider:
    return FakeProvider()
