"""Bad input never crashes ``parse``: an unreadable path and a bad ``pages`` value return a failed result with
``invalid_request`` (rule 3)."""

from __future__ import annotations

import pytest

from adapters.readers import FileReader
from application.ports import ParseOptions, ParseRequest
from domain.errors import InvalidRequest, spec_for

from .corpus_files import CORPUS
from .test_use_case import service


@pytest.mark.req("REQ-13")
def test_missing_path_returns_failed_result(tmp_path):
    svc, _, _ = service()
    result = svc.parse(ParseRequest(path=tmp_path / "nope.csv"))
    assert result.metadata.status == "failed"
    assert result.metadata.error_code == "invalid_request"
    assert spec_for(result.metadata.error_code).http_status == 400


@pytest.mark.req("REQ-13")
def test_directory_path_returns_failed_result(tmp_path):
    svc, _, _ = service()
    result = svc.parse(ParseRequest(path=tmp_path, options=ParseOptions(use_cache=False)))
    assert result.metadata.error_code == "invalid_request"


@pytest.mark.req("REQ-13")
@pytest.mark.parametrize("pages", ["9", "3-1", "x"])
def test_bad_pages_is_invalid_request_not_unsupported_file(pages):
    for name in ("digital.pdf", "scan_multi.tiff"):
        with pytest.raises(InvalidRequest):
            FileReader().read((CORPUS / name).read_bytes(), name, pages=pages)
        with pytest.raises(InvalidRequest):
            FileReader().read((CORPUS / name).read_bytes(), name, pages=pages, preview=True)


@pytest.mark.req("REQ-13")
def test_bad_pages_through_parse_fails_with_invalid_request():
    svc, _, _ = service()
    request = ParseRequest(
        data=(CORPUS / "digital.pdf").read_bytes(), filename="digital.pdf", options=ParseOptions(pages="99")
    )
    assert svc.parse(request).metadata.error_code == "invalid_request"
