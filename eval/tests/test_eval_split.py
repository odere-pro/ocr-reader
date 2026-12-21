from __future__ import annotations

from pathlib import Path

import pytest
from devkit_evals.cases import Case

from evaltask.split import DIGEST_FILE, files_digest, main


def _tree(root: Path) -> list[Case]:
    for name, text in {
        "in/t.csv": "a",
        "in/t.truth.csv": "b",
        "cas/t/job.json": "c",
        "in/d.csv": "d",
        "in/d.truth.csv": "e",
    }.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding="utf-8")
    test = Case("t", ("csv",), "test", {"truth": "in/t.truth.csv"}, input={"file": "in/t.csv", "cassette": "cas/t"})
    dev = Case("d", ("csv",), "dev", {"truth": "in/d.truth.csv"}, input={"file": "in/d.csv"})
    return [test, dev]


@pytest.mark.req("REQ-30")
@pytest.mark.parametrize("name", ["in/t.csv", "in/t.truth.csv", "cas/t/job.json"])
def test_an_edit_of_a_test_file_changes_the_digest(tmp_path: Path, name: str) -> None:
    cases = _tree(tmp_path)
    before = files_digest(cases, tmp_path)
    (tmp_path / name).write_text("edited", encoding="utf-8")
    assert files_digest(cases, tmp_path) != before


@pytest.mark.req("REQ-30")
def test_an_edit_of_a_dev_file_keeps_the_digest(tmp_path: Path) -> None:
    cases = _tree(tmp_path)
    before = files_digest(cases, tmp_path)
    (tmp_path / "in/d.truth.csv").write_text("edited", encoding="utf-8")
    assert files_digest(cases, tmp_path) == before


@pytest.mark.req("REQ-30")
def test_a_missing_test_file_changes_the_digest(tmp_path: Path) -> None:
    cases = _tree(tmp_path)
    before = files_digest(cases, tmp_path)
    (tmp_path / "in/t.truth.csv").unlink()
    assert files_digest(cases, tmp_path) != before


@pytest.mark.req("REQ-30")
def test_check_fails_until_freeze_writes_the_digest(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    cases = _tree(tmp_path)
    (tmp_path / "eval").mkdir()
    assert main(["check"], cases, tmp_path) == 1
    assert main(["freeze"], cases, tmp_path) == 0
    assert main(["check"], cases, tmp_path) == 0
    (tmp_path / "in/t.csv").write_text("edited", encoding="utf-8")
    assert main(["check"], cases, tmp_path) == 1
    out = capsys.readouterr().out
    assert f"eval/{DIGEST_FILE}: OK" in out
    assert f"eval/{DIGEST_FILE}: FAILED" in out
