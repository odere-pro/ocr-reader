"""Stdio worker: frames, parity with the library, a silent stdout and stderr, and an end to every job."""

from __future__ import annotations

import io
import json
import os
import signal
import struct
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import pytest

from adapters.worker import serve as serve_module
from adapters.worker.frames import MAX_HEADER_BYTES, FrameError, read_request, write_response
from adapters.worker.serve import EXIT_BAD_FRAME, answer, serve
from application.ports import ParseOptions, ParseRequest
from domain import report as domain_report
from domain.errors import ConfigurationError
from domain.export import host_csv
from domain.report import SCHEMA_VERSION
from wiring import ReaderConfig, build_service, build_worker_service

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / "tests" / "corpus"
MODEL_FREE = ("hb_export.csv", "statement.xlsx", "statement.ods", "html_export.xls", "fixed_width.txt", "digital.pdf")
CANARY = "KANARIEFAGEL9876543210"
CSV = f"Date;Description;Amount;Balance\n2026-01-02;{CANARY};-1,00;9,00\n2026-01-03;TWO;-1,00;8,00\n".encode()


def frame(data: bytes = b"", **header: Any) -> bytes:
    head = {"protocol": 1, "id": "j1", "op": "parse", "size": len(data)} | header
    raw = json.dumps(head).encode()
    return struct.pack(">I", len(raw)) + raw + data


def replies(raw: bytes) -> list[dict[str, Any]]:
    out, stream = [], io.BytesIO(raw)
    while prefix := stream.read(4):
        out.append(json.loads(stream.read(struct.unpack(">I", prefix)[0])))
    return out


def run_worker(stdin: bytes, *, env: dict[str, str] | None = None, code: str | None = None):
    argv = [sys.executable, "-B", *(["-c", code] if code else ["-m", "adapters.worker"])]
    return subprocess.run(  # noqa: S603  (fixed argv: this interpreter and the worker)
        argv, input=stdin, capture_output=True, timeout=90, cwd=ROOT, env=os.environ | (env or {})
    )


# --------------------------------------------------------------------------- frames


@pytest.mark.req("REQ-19")
@pytest.mark.parametrize(
    "raw",
    [
        b"\x00\x00",
        struct.pack(">I", 0),
        struct.pack(">I", MAX_HEADER_BYTES + 1),
        struct.pack(">I", 10) + b"{",
        struct.pack(">I", 4) + b"nope",
        frame(b"abc")[:-1],
        frame(protocol=2),
        frame(op="exec"),
        frame(id="../x"),
        frame(path="/etc/passwd"),
        frame(options={"force_ocr": True}),
        frame(size=11),
    ],
    ids=[
        *("short_prefix", "empty_header", "long_header", "short_header", "bad_json", "short_body", "other_protocol"),
        *("other_op", "bad_id", "unknown_field", "option_not_allowed", "over_the_limit"),
    ],
)
def test_a_bad_frame_is_refused_without_quoting_it(raw: bytes):
    with pytest.raises(FrameError) as caught:
        read_request(io.BytesIO(raw), max_bytes=10)

    assert "passwd" not in str(caught.value)


@pytest.mark.req("REQ-19")
def test_an_oversized_file_is_refused_before_it_is_read():
    stream = io.BytesIO(frame(size=10**12))

    with pytest.raises(FrameError, match="size limit"):
        read_request(stream, max_bytes=10)


@pytest.mark.req("REQ-19")
def test_the_end_of_the_stream_is_no_error():
    assert read_request(io.BytesIO(b""), max_bytes=10) is None


@pytest.mark.req("REQ-19")
def test_a_response_over_the_cap_is_refused(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr("adapters.worker.frames.MAX_RESPONSE_BYTES", 10)

    with pytest.raises(FrameError):
        write_response(io.BytesIO(), {"a": "x" * 20})


# --------------------------------------------------------------------------- jobs


def volatile_free(reply: dict[str, Any]) -> tuple[Any, ...]:
    return reply["report"], reply["csv"], reply["metadata"]["status"], reply["metadata"]["quality"]


@pytest.mark.req("REQ-19")
@pytest.mark.parametrize("name", MODEL_FREE)
def test_the_worker_reads_a_file_as_the_library_does(name: str, tmp_path: Path):
    data = (CORPUS / name).read_bytes()
    sink = io.BytesIO()
    config = ReaderConfig(provider="none", record_runs=False, out_dir=tmp_path, recipes_dir=tmp_path / "recipes")

    serve(build_worker_service(), io.BytesIO(frame(data, filename=name)), sink, max_bytes=10**8)
    with build_service(config) as service:
        result = service.parse(
            ParseRequest(data=data, filename=name, options=ParseOptions(use_agents=False, learn_recipes=False))
        )

    [reply] = replies(sink.getvalue())
    assert reply["schema_version"] == SCHEMA_VERSION
    assert volatile_free(reply) == (
        result.report.model_dump(mode="json"),
        result.csv,
        result.metadata.status,
        result.metadata.quality.model_dump(mode="json"),
    )


@pytest.mark.req("REQ-19")
@pytest.mark.parametrize(
    ("name", "code"),
    [("scan_150dpi.png", "model_unavailable"), ("protected.pdf", "encrypted_file")],
)
def test_a_file_the_worker_cannot_read_fails_with_its_code_and_the_worker_goes_on(name: str, code: str):
    data = (CORPUS / name).read_bytes()
    sink = io.BytesIO()
    source = io.BytesIO(frame(data, filename=name) + frame(CSV, id="j2", filename="a.csv") + frame(id="j3", op="hello"))

    assert serve(build_worker_service(), source, sink, max_bytes=10**8) == 0

    bad, good, hello = replies(sink.getvalue())
    assert (bad["ok"], bad["metadata"]["error_code"]) == (False, code)
    assert (good["ok"], good["id"], hello["ok"]) == (True, "j2", True)


@pytest.mark.req("REQ-19")
def test_an_empty_file_and_a_crash_are_error_replies_without_document_text():
    class Crash:
        def parse(self, request: ParseRequest):
            raise RuntimeError(f"cell {CANARY}")

    request, data = read_request(io.BytesIO(frame(CSV)), 10**6) or pytest.fail("no frame")
    empty, _ = read_request(io.BytesIO(frame()), 10**6) or pytest.fail("no frame")

    crash = answer(Crash(), request, data)
    assert crash["error"]["code"] == "internal"
    assert CANARY not in json.dumps(crash)
    assert answer(Crash(), empty, b"")["error"]["code"] == "invalid_request"


@pytest.mark.req("REQ-19")
def test_misconfiguration_ends_the_worker():
    class Broken:
        def parse(self, request: ParseRequest):
            raise ConfigurationError("no adapter")

    request, data = read_request(io.BytesIO(frame(CSV)), 10**6) or pytest.fail("no frame")
    with pytest.raises(ConfigurationError):
        answer(Broken(), request, data)


@pytest.mark.req("REQ-19")
def test_the_worker_ends_after_its_job_limit():
    sink = io.BytesIO()
    source = io.BytesIO(frame(CSV, filename="a.csv") * 3)

    assert serve(build_worker_service(), source, sink, max_bytes=10**6, max_jobs=2) == 0
    assert len(replies(sink.getvalue())) == 2


@pytest.mark.req("REQ-19")
def test_the_worker_service_keeps_nothing_between_jobs():
    service = build_worker_service()
    first = service.parse(ParseRequest(data=CSV, filename="a.csv", options=ParseOptions(use_agents=False)))

    assert service.get_job_rows(first.job_id) is None
    assert service.get_run(first.metadata.run_id) is None
    assert CANARY not in repr(vars(service))


# --------------------------------------------------------------------------- the process


@pytest.mark.req("REQ-19")
def test_the_process_writes_frames_to_stdout_and_no_document_text_to_stderr(tmp_path: Path):
    alive = tmp_path / "alive"
    done = run_worker(
        frame(CSV, filename=f"{CANARY}.csv") + frame(b"%PDF-1.7 " + CANARY.encode(), id="j2", filename="b.pdf"),
        env={"OCR_READER_ALIVE_FILE": str(alive)},
    )

    good, bad = replies(done.stdout)
    assert (done.returncode, good["ok"], bad["ok"]) == (0, True, False)
    assert CANARY not in done.stderr.decode()
    assert alive.exists()


@pytest.mark.req("REQ-19")
def test_a_bad_frame_ends_the_process_with_its_code():
    done = run_worker(frame(CSV, filename="a.csv") + struct.pack(">I", 5) + CANARY.encode())

    assert done.returncode == EXIT_BAD_FRAME
    assert len(replies(done.stdout)) == 1
    assert CANARY not in done.stderr.decode()


@pytest.mark.req("REQ-19")
def test_a_library_that_prints_cannot_break_a_frame():
    code = (
        "import os, adapters.worker.serve as s\n"
        "real = s.answer\n"
        f"def loud(*a):\n    os.write(1, b'{CANARY}'); os.write(2, b'{CANARY}'); print('{CANARY}')\n"
        "    return real(*a)\n"
        "s.answer = loud\nraise SystemExit(s.main())\n"
    )
    done = run_worker(frame(CSV, filename="a.csv"), code=code)

    assert len(replies(done.stdout)) == 1
    assert CANARY not in done.stderr.decode()


@pytest.mark.req("REQ-19")
def test_native_code_that_never_returns_is_ended():
    code = (  # sorted() over a big int range holds the interpreter lock: no Python signal handler would run
        "import adapters.worker.serve as s, ctypes, signal\n"
        "s.KILL_GRACE_S = 0.2\n"
        "s._parse = lambda *a: ctypes.PyDLL(None).sleep(60)\n"
        "raise SystemExit(s.main())\n"
    )
    start = time.monotonic()
    done = run_worker(frame(CSV, options={"timeout_s": 0.2}), code=code)

    assert done.returncode == -signal.SIGALRM
    assert done.stdout == b""
    assert time.monotonic() - start < 45


@pytest.mark.req("REQ-19")
def test_the_worker_loads_no_client_server_or_database_library():
    code = (
        "import sys, wiring, adapters.worker.serve\nwiring.build_worker_service()\n"
        "bad = {'httpx', 'rich', 'typer', 'sqlite3', 'fastapi', 'mcp', 'uvicorn', 'tomli_w'} & set(sys.modules)\n"
        "raise SystemExit(','.join(sorted(bad)) or 0)\n"
    )
    done = run_worker(b"", code=code)

    assert (done.returncode, done.stderr) == (0, b"")


@pytest.mark.req("REQ-19")
def test_a_job_limit_is_capped():
    request, _ = read_request(io.BytesIO(frame(CSV, options={"timeout_s": 10**6})), 10**6) or pytest.fail("no frame")

    assert serve_module._limit(request) == serve_module.MAX_TIMEOUT_S


# --------------------------------------------------------------------------- reply: "csv"


def reply_for(data: bytes, name: str, **options: Any) -> dict[str, Any]:
    sink = io.BytesIO()
    serve(build_worker_service(), io.BytesIO(frame(data, filename=name, options=options)), sink, max_bytes=10**8)
    [reply] = replies(sink.getvalue())
    return reply


def metadata_free(reply: dict[str, Any]) -> tuple[Any, ...]:
    return reply["metadata"]["status"], reply["metadata"]["quality"]


@pytest.mark.req("REQ-19")
def test_a_csv_reply_has_the_csv_and_the_host_fields_and_no_report():
    reply = reply_for(CSV, "a.csv", reply="csv")

    assert {"report", "csv", "metadata", "source_columns", "pending_rows"} & reply.keys() == {
        "csv",
        "metadata",
        "source_columns",
        "pending_rows",
    }
    assert reply["ok"]


@pytest.mark.req("REQ-19")
def test_a_csv_reply_is_the_host_csv_of_the_default_report_and_keeps_its_other_fields():
    default = reply_for(CSV, "a.csv")
    reply = reply_for(CSV, "a.csv", reply="csv")

    assert reply["csv"] == host_csv(domain_report.StatementReport.model_validate(default["report"]), "a.csv")
    assert reply["source_columns"] == default["report"]["source_columns"]
    assert reply["pending_rows"] == default["report"]["pending_rows"]
    assert metadata_free(reply) == metadata_free(default)
    assert "location" not in reply["metadata"]["recipe"]


@pytest.mark.req("REQ-19")
@pytest.mark.parametrize("options", [{}, {"reply": "report"}], ids=["no_reply", "report_reply"])
def test_the_default_reply_keeps_its_keys(options: dict[str, Any]):
    reply = reply_for(CSV, "a.csv", **options)

    assert set(reply) == {"protocol", "id", "schema_version", "ok", "report", "metadata", "csv"}


@pytest.mark.req("REQ-19")
@pytest.mark.parametrize("value", ["KANARIE-REPLY", "", 3, None])
def test_another_reply_is_an_invalid_request_that_is_not_quoted(value: object):
    with pytest.raises(FrameError) as caught:
        read_request(io.BytesIO(frame(options={"reply": value})), max_bytes=10)

    assert "KANARIE" not in str(caught.value)


@pytest.mark.req("REQ-19")
def test_an_unknown_option_is_still_refused_next_to_reply():
    with pytest.raises(FrameError):
        read_request(io.BytesIO(frame(options={"reply": "csv", "force_ocr": True})), max_bytes=10)


@pytest.mark.req("REQ-19")
def test_a_csv_reply_over_the_cap_is_refused(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr("adapters.worker.frames.MAX_RESPONSE_BYTES", 10)

    with pytest.raises(FrameError):
        reply_for(CSV, "a.csv", reply="csv")
