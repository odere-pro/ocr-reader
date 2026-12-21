from __future__ import annotations

import os

import pytest
from devkit_evals.calls import Traced
from devkit_evals.cases import Case

from evaltask import record_run


def _case(case_id: str, tags: tuple[str, ...], **inputs: str) -> Case:
    return Case(id=case_id, tags=tags, split="dev", expected={}, input={"file": f"x/{case_id}.png", **inputs})


@pytest.mark.req("REQ-24")
def test_the_recorder_parses_only_model_cases_without_scripted_answers() -> None:
    cases = [
        _case("scan", ("image", "model"), cassette="tests/cassettes/scan.png"),
        _case("csv", ("csv", "no_model")),
        _case("recipe", ("csv", "model"), answers="a.json"),
    ]
    seen: list[str] = []

    def parse(case: Case, model: str) -> Traced:
        seen.append(case.id)
        return Traced({"status": "needs_review", "rows": [{}]}, ())

    lines = record_run.record_all(cases, "qwen3.5:latest", parse)
    assert seen == ["scan"]
    assert lines == ["scan: needs_review, 1 rows"]
    assert "EVAL_RECORD" not in os.environ


@pytest.mark.req("REQ-24")
def test_the_recorder_refuses_the_replay_model() -> None:
    with pytest.raises(SystemExit):
        record_run.main(["--model", "replay"])


@pytest.mark.req("REQ-24")
def test_the_stale_option_skips_a_cassette_of_the_current_prompt_set() -> None:
    cases = [
        _case("current", ("pdf", "model"), cassette="tests/cassettes/scan_300dpi.pdf"),
        _case("missing", ("pdf", "model"), cassette="tests/fixtures/eval/cassettes/none.pdf"),
    ]
    seen: list[str] = []

    def parse(case: Case, model: str) -> Traced:
        seen.append(case.id)
        return Traced({"status": "ok", "rows": []}, ())

    record_run.record_all(cases, "qwen3.5:latest", parse, stale_only=True)
    assert seen == ["missing"]
