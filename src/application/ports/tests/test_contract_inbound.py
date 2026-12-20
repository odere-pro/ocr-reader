from __future__ import annotations

from typing import Any

import pytest

from application.ports import ParseRequest, Readiness
from application.ports.fakes import FakeStatementService
from domain.kernel.errors import InvalidRequest, OcrReaderError, StorageFailed
from domain.kernel.report import Quality
from tests.test_use_case import service

pytestmark = pytest.mark.req("REQ-28")

CONTRACTS = (
    "ParseStatement",
    "InspectStatement",
    "ValidateStatement",
    "GetRunMetadata",
    "RecordRun",
    "CheckReadiness",
    "CancelRuns",
    "ResetLogs",
)
STANDARD_CSV = "booking_date,description,amount,currency\n2026-10-01,x,-1.00,SEK\n"


@pytest.fixture(params=["fake", "real"])
def svc(request: pytest.FixtureRequest) -> Any:
    return FakeStatementService() if request.param == "fake" else service()[0]


def test_an_empty_file_fails_and_the_read_ports_answer(svc: Any) -> None:
    assert svc.parse(ParseRequest(data=b"", filename="empty.csv")).metadata.status == "failed"
    assert svc.inspect(b"a;b\n1;2\n", "x.csv").filename == "x.csv"
    assert isinstance(svc.validate_csv(STANDARD_CSV), Quality)
    assert isinstance(svc.ready(), Readiness)
    assert svc.get_run("missing") is None
    assert svc.get_job_rows("0123456789abcdef") is None
    with pytest.raises(InvalidRequest):
        svc.get_job_rows("../../etc")
    with pytest.raises(OcrReaderError):
        svc.validate_csv("a;b\n1;2\n")


def test_run_ports_need_a_run_database(svc: Any) -> None:
    for call in (svc.active_runs, lambda: svc.cancel_run("r1"), lambda: svc.reset_logs("events")):
        with pytest.raises(StorageFailed):
            call()
    with pytest.raises(InvalidRequest):
        svc.reset_logs("nope")
