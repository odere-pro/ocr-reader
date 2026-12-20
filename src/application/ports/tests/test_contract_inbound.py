from __future__ import annotations

from typing import Any

import pytest

from application.pipeline import SurfaceViews
from application.ports import ParseRequest, Readiness
from application.ports.fakes import FakeStatementService, FakeSurfaceViews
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
    "PublicRunView",
    "ValidateAccounts",
    "SurfaceInput",
    "RunDeadline",
)
STANDARD_CSV = "booking_date,description,amount,currency\n2026-10-01,x,-1.00,SEK\n"


@pytest.fixture(params=["fake", "real"])
def svc(request: pytest.FixtureRequest) -> Any:
    return FakeStatementService() if request.param == "fake" else service()[0]


@pytest.fixture(params=["fake", "real"])
def views(request: pytest.FixtureRequest) -> Any:
    return FakeSurfaceViews() if request.param == "fake" else SurfaceViews()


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


def test_views_hide_private_errors_and_check_input(views: Any) -> None:
    assert views.public_error("internal", "x") == "The run failed."
    assert views.public_error("no_table_found", "no table") == "no table"
    assert views.public_metadata({"run_id": "r"})["run_id"] == "r"
    assert isinstance(views.transactions_csv([]), str)
    assert views.checked_currency("SEK") == "SEK"
    with pytest.raises(InvalidRequest):
        views.checked_currency("sek")
    assert views.checked_options(wide=True).wide
    assert len(views.untrusted_label("Datum" * 40)) <= 48
    with views.default_limit(5.0):
        pass
