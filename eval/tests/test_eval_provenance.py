from __future__ import annotations

from collections.abc import Iterator

import pytest
from devkit_evals.cases import Case

from adapters.models.prompts import prompt_set_hash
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
