from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from pathlib import Path
from typing import cast

import pytest

from adapters.dashboard import Dashboard
from adapters.sidecar.build import build_sidecar
from adapters.sidecar.settings import SidecarSettings
from adapters.sidecar.store_ops import QUERY_ROWS, READ_ONLY, deny_attach
from adapters.sidecar.tests.running import running_sidecar
from adapters.sidecar_client import SidecarConnection, SidecarLink, SidecarRunCancels, SidecarServiceNotes
from adapters.sidecar_client.clients import SidecarRunRecorder
from application.ports.fakes import failed_metadata
from domain.kernel.errors import InvalidRequest, StorageFailed

pytestmark = pytest.mark.req("REQ-28")

RUN_ID = "ab12cd34ef56ab78"


@pytest.fixture
def link(tmp_path: Path) -> Iterator[SidecarLink]:
    sidecar = build_sidecar(SidecarSettings(provider="none", out_dir=tmp_path, run_db=tmp_path / "runs.db"), {})
    with running_sidecar(sidecar.handlers) as path:
        yield SidecarLink(path, time_limit_s=5.0)
    for close in sidecar.closers:
        close()


def _dashboard(link: SidecarLink, tmp_path: Path) -> Dashboard:
    return Dashboard(
        tmp_path / "absent.db",
        connect=lambda: cast("sqlite3.Connection", SidecarConnection(link)),
        cancel=SidecarRunCancels(link).request,
    )


def test_the_dashboard_shows_the_runs_the_sidecar_holds(link: SidecarLink, tmp_path: Path) -> None:
    meta = failed_metadata("x.csv", "empty_file").model_copy(update={"run_id": RUN_ID})
    SidecarRunRecorder(link).add_run(meta.model_dump(mode="json"))
    dash = _dashboard(link, tmp_path)

    assert json.loads(dash.overview())["recent"]["rows"][0][0] == RUN_ID
    assert json.loads(dash.runs())["table"]["rows"][0][0] == RUN_ID
    assert json.loads(dash.run(RUN_ID))["finished"]
    assert json.loads(dash.sql("SELECT run_id FROM runs"))["table"]["rows"] == [[RUN_ID]]
    assert json.loads(dash.metric_tables())["tables"]
    assert json.loads(dash.metrics())["jobs"] == 1
    assert json.loads(dash.health()) == {"status": "ok"}
    assert not (tmp_path / "absent.db").exists()


def test_a_write_query_through_the_sidecar_is_refused(link: SidecarLink, tmp_path: Path) -> None:
    data = json.loads(_dashboard(link, tmp_path).sql("DELETE FROM runs"))
    with pytest.raises(sqlite3.Error):
        SidecarConnection(link).execute("WITH x AS (SELECT 1) DELETE FROM runs")
    with pytest.raises(sqlite3.Error, match=READ_ONLY):
        SidecarConnection(link).execute("DELETE FROM runs")

    assert READ_ONLY in data["error"]
    assert data["table"] is None


def test_service_notes_and_logs_go_to_the_sidecar_database(link: SidecarLink) -> None:
    notes = SidecarServiceNotes(link)
    notes.service_seen("dash", ok=True)
    notes.emit("log.server", level="info", message="started", origin="server")
    notes.prune(30)
    conn = SidecarConnection(link)

    assert [tuple(r) for r in conn.execute("SELECT name, ok FROM services").fetchall()] == [("dash", 1)]
    found = conn.execute("SELECT COUNT(*) AS n FROM events WHERE event = ?", ["log.server"]).fetchone()
    assert found is not None
    assert found["n"] == 1


def test_a_lost_database_gives_a_database_error(link: SidecarLink, tmp_path: Path) -> None:
    (tmp_path / "runs.db").unlink()
    (tmp_path / "runs.db").mkdir()

    with pytest.raises(sqlite3.Error):
        SidecarConnection(link).execute("SELECT COUNT(*) FROM runs")


def test_a_query_gives_at_most_the_row_limit(link: SidecarLink) -> None:
    sql = "WITH RECURSIVE n(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM n LIMIT ?) SELECT x FROM n"

    assert len(SidecarConnection(link).execute(sql, [QUERY_ROWS + 5]).fetchall()) == QUERY_ROWS


@pytest.mark.parametrize(
    ("op", "body"),
    [
        ("query", {"sql": 1}),
        ("query", {"sql": "SELECT 1", "args": "x"}),
        ("service_seen", {"name": "dash"}),
        ("service_seen", {"name": "dash", "ok": "yes"}),
        ("prune", {"days": 0}),
        ("prune", {"days": True}),
    ],
)
def test_a_bad_store_op_body_gives_invalid_request(link: SidecarLink, op: str, body: dict[str, object]) -> None:
    with pytest.raises(InvalidRequest):
        link.call(op, body, down=StorageFailed)


def test_attach_and_a_long_query_through_the_sidecar_are_stopped(link: SidecarLink) -> None:
    conn = SidecarConnection(link)
    endless = "WITH RECURSIVE n(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM n) SELECT COUNT(*) FROM n"

    with pytest.raises(sqlite3.Error):
        conn.execute("ATTACH 'x.db' AS x")
    with pytest.raises(sqlite3.Error, match="interrupted"):
        conn.execute(endless)


def test_the_query_connection_refuses_attach(tmp_path: Path) -> None:
    conn = sqlite3.connect(tmp_path / "a.db")
    conn.set_authorizer(deny_attach)

    with pytest.raises(sqlite3.DatabaseError, match="not authorized"):
        conn.execute(f"ATTACH '{tmp_path / 'b.db'}' AS b")
    conn.close()
