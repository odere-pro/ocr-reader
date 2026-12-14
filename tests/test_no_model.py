from __future__ import annotations

from pathlib import Path

import pytest

from application.ports import ParseRequest
from wiring import ReaderConfig, build_service

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.req("REQ-13")
def test_a_scan_fails_cleanly_in_a_process_with_no_model_server(tmp_path: Path) -> None:
    config = ReaderConfig(provider="none", out_dir=tmp_path / "out", recipes_dir=tmp_path / "recipes")
    with build_service(config) as service:
        data = (ROOT / "tests" / "pdf" / "scanned.pdf").read_bytes()
        result = service.parse(ParseRequest(data=data, filename="scanned.pdf"))
    assert not result.ok
    assert result.metadata.error_code == "model_unavailable"
    assert result.report.transactions == []
