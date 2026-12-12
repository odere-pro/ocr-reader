# pii-scan: synthetic
"""``share-runs`` and ``parse --share-run``: host runs on the container dashboard, without any document content."""

from __future__ import annotations

import http.server
import json
import threading
from collections.abc import Iterator
from pathlib import Path

import pytest
from typer.testing import CliRunner

from adapters.cli.app import app
from domain.report import ProcessMetadata

CORPUS = Path(__file__).parent / "corpus"
FILE = CORPUS / "hb_export.csv"


class Api(http.server.HTTPServer):
    bodies: list[dict]
    known: set[str]
    answer: int | None


@pytest.fixture
def api(monkeypatch: pytest.MonkeyPatch) -> Iterator[Api]:
    class Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            server.bodies.append(body)
            code = server.answer or (200 if body["run_id"] in server.known else 201)
            server.known.add(body["run_id"])
            self.send_response(code)
            self.end_headers()

        def log_message(self, format: str, *args: object) -> None: ...

    server = Api(("127.0.0.1", 0), Handler)
    server.bodies, server.known, server.answer = [], set(), None
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("OCR_READER_API_PORT", str(server.server_port))
    monkeypatch.setenv("http_proxy", "http://127.0.0.1:1")
    yield server
    server.shutdown()
    server.server_close()


def run(*args: object) -> tuple[int, str]:
    result = CliRunner().invoke(app, [str(a) for a in args])
    return result.exit_code, result.output


def parse(out: Path, *args: object) -> tuple[int, str]:
    return run("parse", FILE, "-o", out, "--no-agents", "--no-learn", *args)


@pytest.mark.req("REQ-26")
def test_parse_sends_nothing_unless_asked(api: Api, tmp_path: Path):
    assert parse(tmp_path)[0] == 0
    assert api.bodies == []


@pytest.mark.req("REQ-26")
@pytest.mark.parametrize("how", ["option", "environment"])
def test_parse_shares_its_run_without_content(how: str, api: Api, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """What the endpoint demands. A hash still names its file."""
    if how == "environment":
        monkeypatch.setenv("OCR_READER_SHARE_RUN", "1")
    code, _ = parse(tmp_path, *(["--share-run"] if how == "option" else []))

    assert code == 0
    (body,) = api.bodies
    meta = ProcessMetadata.model_validate(body)
    assert (meta.interface, meta.status, meta.quality.rows) == ("cli", "ok", 46)
    text = json.dumps(body)
    assert FILE.name not in text
    assert str(tmp_path) not in text
    assert meta.input.sha256 == meta.idempotency_key == ""


@pytest.mark.req("REQ-26")
def test_a_server_that_is_down_never_fails_the_parse(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("OCR_READER_API_PORT", "1")
    code, output = parse(tmp_path, "--share-run")

    assert code == 0
    assert "not shared" in output


@pytest.mark.req("REQ-26")
def test_a_port_that_is_no_number_never_fails_the_parse(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("OCR_READER_API_PORT", "8000@example.com")
    code, output = parse(tmp_path, "--share-run")

    assert code == 0
    assert "not shared" in output


@pytest.mark.req("REQ-26")
def test_share_runs_sends_the_earlier_runs_once(api: Api, tmp_path: Path):
    parse(tmp_path)
    first, second = run("share-runs", "-o", tmp_path), run("share-runs", "-o", tmp_path)

    assert first == (0, "1 run(s) shared, 0 known already\n")
    assert second == (0, "0 run(s) shared, 1 known already\n")


@pytest.mark.req("REQ-26")
def test_share_runs_fails_when_the_server_refuses(api: Api, tmp_path: Path):
    parse(tmp_path)
    api.answer = 400
    code, output = run("share-runs", "-o", tmp_path)

    assert code == 1
    assert "not shared" in output


@pytest.mark.req("REQ-26")
def test_share_runs_skips_broken_lines(api: Api, tmp_path: Path):
    parse(tmp_path)
    with (tmp_path / "runs.jsonl").open("a") as f:
        f.write('{"cut\n[]\n{}\n')
    code, output = run("share-runs", "-o", tmp_path)

    assert (code, len(api.bodies)) == (1, 1)
    assert "3 line(s) not readable" in output


@pytest.mark.req("REQ-26")
def test_share_runs_without_a_run_log(tmp_path: Path):
    assert run("share-runs", "-o", tmp_path)[0] == 1
