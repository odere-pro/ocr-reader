"""A stored error names no host path; the local event log keeps the full text."""

from __future__ import annotations

from pathlib import Path

import pytest

from adapters.readers import FileReader
from adapters.recipes import MemoryRecipeStore
from adapters.store.fs import FsArtifactStore
from application.public_view import without_paths
from domain.errors import ModelUnavailable

from .test_use_case import hb_csv, req, service

HOST_PATH = "/Users/some one/.ocr-reader/recipes/bank-csv.toml"


class _FullDisk(MemoryRecipeStore):
    def save(self, recipe, sample):
        raise PermissionError(13, "Permission denied", HOST_PATH)


@pytest.mark.req("REQ-13")
def test_a_recipe_that_cannot_be_saved_leaves_no_host_path_in_the_metadata(tmp_path: Path):
    svc, _, events = service(recipes=_FullDisk())
    svc.store = FsArtifactStore(tmp_path)
    r = svc.parse(req(*hb_csv()))
    assert (r.metadata.status, r.metadata.error_code) == ("failed", "internal")
    assert r.metadata.error == "PermissionError: [Errno 13] Permission denied: 'bank-csv.toml'"
    stored = (tmp_path / r.job_id / "metadata.json").read_text()
    assert "some one" not in stored
    assert "some one" not in (tmp_path / "runs.jsonl").read_text()
    logged = next(fields for name, fields in events.events if name == "job.failed")
    assert HOST_PATH in logged["error"]


@pytest.mark.req("REQ-13")
@pytest.mark.parametrize(
    ("error", "code", "text"),
    [
        (TimeoutError(60, "timed out", "/Volumes/nas/x.csv"), "timeout", "TimeoutError: [Errno 60] timed out: 'x.csv'"),
        (ModelUnavailable("no answer, see /var/log/ollama.log"), "model_unavailable", "no answer, see ollama.log"),
        (RuntimeError("disk on fire"), "internal", "RuntimeError: disk on fire"),
    ],
)
def test_every_error_code_is_stored_without_paths(error, code, text):
    class Failing(FileReader):
        def read(self, *args, **kwargs):
            raise error

    svc, _, _ = service()
    svc.reader = Failing()
    r = svc.parse(req(*hb_csv()))
    assert (r.metadata.error_code, r.metadata.error) == (code, text)


@pytest.mark.req("REQ-13")
@pytest.mark.parametrize(
    "text",
    [
        "ollama at http://127.0.0.1:11434 unreachable: refused",
        "ollama /api/chat returned 404: model not found",
        "openai /v1/chat/completions returned non-JSON response",
        "page 1/3 of 2026/09/28: columns Datum/Belopp/Saldo, n/a",
        "file:statement.csv / 3 rows",
    ],
)
def test_text_that_is_no_host_path_is_kept(text):
    assert without_paths(text) == text


@pytest.mark.req("REQ-13")
@pytest.mark.parametrize(
    ("text", "safe"),
    [
        ("cannot move '/a/b c/d.x' to \"/e/it's/f.y\"", "cannot move 'd.x' to \"f.y\""),
        ("PosixPath('/private/tmp/out/raw')", "PosixPath('raw')"),
        ("open /home/kim/out/ failed", "open out failed"),
        ("see file:///Users/kim/out/r.json", "see r.json"),
        ("in ~/.ocr-reader/recipes/r.toml", "in r.toml"),
        ("path=/opt/data/x.db,busy", "path=x.db,busy"),
        (r"cannot read 'C:\Users\kim\x.csv'", "cannot read 'x.csv'"),
        ("error:/Users/kim/x.csv", "error:x.csv"),
        ("open C:/Users/kim/x.csv", "open x.csv"),
        (r"open \\nas\share\x.csv", "open x.csv"),
        ("open /Users/John Q Smith/s.pdf now", "open s.pdf now"),
        ("open /api/../Users/kim/x.csv", "open x.csv"),
    ],
)
def test_a_host_path_becomes_its_last_part(text, safe):
    assert without_paths(text) == safe
