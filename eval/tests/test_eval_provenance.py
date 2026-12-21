from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from devkit_evals.cases import Case

from adapters.models.digest import DigestGuard, load_digests
from adapters.models.prompts import prompt_set_hash
from adapters.models.replay import require_current
from domain.kernel.errors import ModelNotEvaluated
from evaltask import provenance, task
from evaltask.scorer import score

FIXTURES = "tests/fixtures/eval"


def _case() -> Case:
    return Case(
        id="camt",
        tags=("camt053", "no_model"),
        split="dev",
        expected={"truth": f"{FIXTURES}/camt053.xml.truth.csv"},
        input={"file": f"{FIXTURES}/camt053.xml"},
    )


@pytest.mark.req("REQ-24")
def test_the_task_module_names_the_prompt_version_from_the_templates() -> None:
    assert f"prompts@{prompt_set_hash()}" == task.PROMPT_VERSION


@pytest.mark.req("REQ-24")
def test_a_digest_that_changes_during_a_parse_fails_the_case() -> None:
    answers: Iterator[str] = iter(["sha256:old", "sha256:new"])
    out = task.parse_case(_case(), task.REPLAY, digest=lambda _: next(answers)).output
    assert isinstance(out, dict)
    assert out["digest_changed"] is True
    result = score(_case(), out)
    assert not result.passed
    assert "model digest changed during the parse" in result.misses


@pytest.mark.req("REQ-24")
def test_each_parse_records_the_digest_it_saw() -> None:
    provenance.SEEN.clear()
    out = task.parse_case(_case(), task.REPLAY, digest=lambda _: "sha256:one").output
    assert isinstance(out, dict)
    assert out["digest"] == "sha256:one"
    assert "digest_changed" not in out
    assert {"sha256:one"} == provenance.SEEN


@pytest.mark.req("REQ-24")
def test_the_digest_line_names_a_change_during_the_run() -> None:
    assert provenance.digest_line(["a"], lambda: "x") == "Model digest: a."
    assert provenance.digest_line(["b", "a"], lambda: "x") == "Model digests: a, b (changed during the run)."
    assert provenance.digest_line([], lambda: "x") == "Model digest: x."


NEW_BUILD = "sha256:" + "1" * 64


def _guard(tmp_path: Path, allow: str | None) -> DigestGuard:
    config = task.config_for("qwen3.5:latest", tmp_path, allow=allow)
    record = config.model_digests if config.model_digests is not None else load_digests()
    return DigestGuard(lambda: {"models": [{"name": "qwen3.5:latest", "digest": NEW_BUILD}]}, record)


@pytest.mark.req("REQ-24")
def test_a_new_build_runs_in_the_eval_only_with_its_allowed_digest(tmp_path: Path) -> None:
    _guard(tmp_path, NEW_BUILD).check("qwen3.5:latest")
    with pytest.raises(ModelNotEvaluated):
        _guard(tmp_path, None).check("qwen3.5:latest")
    with pytest.raises(ModelNotEvaluated):
        _guard(tmp_path, "sha256:" + "2" * 64).check("qwen3.5:latest")


@pytest.mark.req("REQ-24")
def test_the_app_record_does_not_hold_the_allowed_digest() -> None:
    assert NEW_BUILD not in load_digests().values()


@pytest.mark.req("REQ-24")
def test_the_allowed_digest_line_names_the_variable() -> None:
    assert (
        provenance.allowed_line(NEW_BUILD)
        == f"Allowed digest: {NEW_BUILD} (EVAL_ALLOW_DIGEST); copy it to docs/compliance/models.yaml."
    )
    assert provenance.allowed_line(None) is None


def _job(tmp_path: Path) -> Path:
    job = tmp_path / "out" / "job1"
    (job / "debug").mkdir(parents=True)
    (job / "metadata.json").write_text("{}", encoding="utf-8")
    (job / "debug" / "page-001.md").write_text("| CIRKLE K |", encoding="utf-8")
    return tmp_path / "out"


def _scan_case(**extra: str) -> Case:
    return Case(
        id="s",
        tags=("image", "model"),
        split="dev",
        expected={},
        input={"file": "x/scan_01.png", "cassette": "fx/cassettes/scan_01.png", **extra},
    )


@pytest.mark.req("REQ-24")
def test_a_recording_run_saves_a_cassette_with_its_provenance(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EVAL_COMMIT", "abc1234")
    saved = task.record_case(_scan_case(), "qwen3.5:latest", _job(tmp_path), "sha256:abc", tmp_path)
    assert saved is not None
    assert saved == tmp_path / "fx" / "cassettes" / "scan_01.png"
    meta = require_current(saved, prompt_set_hash())
    assert (meta["model"], meta["model_digest"], meta["commit"]) == ("qwen3.5:latest", "sha256:abc", "abc1234")
    assert (saved / "debug" / "page-001.md").is_file()


@pytest.mark.req("REQ-24")
def test_no_cassette_for_replay_a_routed_model_or_a_scripted_case(tmp_path: Path) -> None:
    out, dest = _job(tmp_path), tmp_path
    assert task.record_case(_scan_case(), task.REPLAY, out, "d", dest) is None
    assert task.record_case(_scan_case(), "openrouter/gemma-3-27b", out, "route", dest) is None
    assert task.record_case(_scan_case(answers="a.json"), "qwen3.5:latest", out, "d", dest) is None
    assert task.record_case(_scan_case(cassette=""), "qwen3.5:latest", out, "d", dest) is None
    assert not (tmp_path / "fx").exists()


@pytest.mark.req("REQ-24")
def test_a_recording_run_keeps_the_debug_files(tmp_path: Path) -> None:
    assert task.config_for("qwen3.5:latest", tmp_path, record=True).keep_files == "always"
    assert task.config_for("qwen3.5:latest", tmp_path).keep_files == "never"


@pytest.mark.req("REQ-24")
def test_a_new_recording_drops_the_old_files_of_the_cassette(tmp_path: Path) -> None:
    old = tmp_path / "fx" / "cassettes" / "scan_01.png" / "debug" / "agent-07.json"
    old.parent.mkdir(parents=True)
    old.write_text("{}", encoding="utf-8")
    task.record_case(_scan_case(), "qwen3.5:latest", _job(tmp_path), "d", tmp_path)
    assert not old.exists()


@pytest.mark.req("REQ-24")
def test_an_eval_parse_never_writes_a_cassette() -> None:
    before = sorted(p.as_posix() for p in (task.ROOT / "tests").rglob("*"))
    task.parse_case(_case(), task.REPLAY)
    assert sorted(p.as_posix() for p in (task.ROOT / "tests").rglob("*")) == before
