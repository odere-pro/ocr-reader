"""An MCP parse without ``timeout_s`` has a time limit of its own; it is no option, so the job id stays the same."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("mcp")

from adapters.mcp.server import create_server
from adapters.mcp.tools import DEFAULT_TIMEOUT_S
from adapters.readers import FileReader
from application import job_scope
from application.ports import ParseOptions

from .test_mcp import Probe, as_service, call, csv_file, data_of, error_of, make_service
from .test_use_case import FakeClock, req, service


class _Watched(FileReader):
    def __init__(self) -> None:
        super().__init__(dpi=72)
        self.left: list[float | None] = []

    def read(self, *args: Any, **kwargs: Any) -> Any:
        self.left.append(job_scope.remaining())
        return super().read(*args, **kwargs)


def _served(tmp_path: Path, clock: FakeClock) -> tuple[Any, Probe, _Watched, str]:
    svc, reader, (name, data) = make_service(), _Watched(), csv_file(60)
    svc.reader, svc.monotonic = reader, clock
    (tmp_path / name).write_bytes(data)
    return create_server(as_service(svc), allowed_roots=[tmp_path]), svc, reader, str(tmp_path / name)


@pytest.mark.req("REQ-18")
def test_the_default_limit_applies_without_a_timeout(tmp_path: Path):
    server, svc, reader, path = _served(tmp_path, FakeClock())
    data_of(call(server, "parse_statement", file_path=path))
    assert reader.left == [DEFAULT_TIMEOUT_S]
    assert svc.seen[0].options == ParseOptions()


@pytest.mark.req("REQ-18")
@pytest.mark.parametrize("timeout_s", [30, DEFAULT_TIMEOUT_S * 2])
def test_an_explicit_timeout_wins(tmp_path: Path, timeout_s: float):
    server, _, reader, path = _served(tmp_path, FakeClock())
    data_of(call(server, "parse_statement", file_path=path, timeout_s=timeout_s))
    assert reader.left == [timeout_s]


@pytest.mark.req("REQ-18")
def test_a_parse_past_the_default_limit_ends_as_a_timeout(tmp_path: Path):
    """Per look at the clock."""
    server, _, _, path = _served(tmp_path, FakeClock(step=DEFAULT_TIMEOUT_S / 5))
    error = error_of(call(server, "parse_statement", file_path=path))
    assert error["code"] == "timeout"
    assert error["message"].startswith("job exceeded ")
    assert "None" not in error["message"]


@pytest.mark.req("REQ-18")
def test_the_default_limit_does_not_change_the_job_id(tmp_path: Path):
    server, _, _, path = _served(tmp_path, FakeClock())
    over_mcp = data_of(call(server, "parse_statement", file_path=path))["job_id"]
    direct = make_service()
    name, data = csv_file(60)
    assert direct.parse(req(name, data)).job_id == over_mcp


@pytest.mark.req("REQ-18")
def test_a_parse_outside_the_default_limit_has_no_deadline():
    svc, _, _ = service(monotonic=FakeClock(step=1e6))
    name, data = csv_file()
    with job_scope.default_limit(5):
        assert svc.parse(req(name, data)).metadata.error_code == "timeout"
    assert svc.parse(req(name, data)).ok


@pytest.mark.req("REQ-18")
def test_the_limit_is_told_to_the_calling_agent(tmp_path: Path):
    server, *_ = _served(tmp_path, FakeClock())
    tool = next(t for t in server._tool_manager.list_tools() if t.name == "parse_statement")
    assert f"{DEFAULT_TIMEOUT_S}" in tool.parameters["properties"]["timeout_s"]["description"]
