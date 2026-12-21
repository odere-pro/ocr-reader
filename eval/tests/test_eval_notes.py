from __future__ import annotations

from datetime import UTC, datetime

import pytest
from devkit_evals.calls import CallStat
from devkit_evals.cases import Case
from devkit_evals.runner import CaseRun, EvalReport, RunInfo, TaskResult

from evaltask.notes import app_notes, model_digest
from evaltask.task import REPLAY

TAGS = {"a": ("csv", "no_model"), "b": ("image", "model")}


def _report(model: str, passes: list[list[bool]]) -> EvalReport:
    runs = tuple(
        tuple(
            CaseRun(cid, n, ok, (), {}, 0.1, calls=(CallStat(model, 10, 5, 200),) if cid == "b" else ())
            for cid, ok in zip(TAGS, run, strict=True)
        )
        for n, run in enumerate(passes, start=1)
    )
    info = RunInfo("ocr-reader", datetime(2026, 12, 16, tzinfo=UTC), model, "local", "v1", "eval", len(runs))
    return EvalReport(info, TaskResult("model", tuple(TAGS), runs, {}), None, ())


def _cases() -> list[Case]:
    return [Case(id=cid, tags=tags, split="dev", expected={}) for cid, tags in TAGS.items()]


@pytest.mark.req("REQ-24")
def test_the_notes_hold_the_spread_the_tokens_the_digest_and_no_text() -> None:
    lines = app_notes(_report("m1", [[True, True], [True, False]]), _cases(), lambda _: "sha256:abc", ())
    assert "Model digest: sha256:abc." in lines
    assert "Pass rate per run: mean 0.750, spread 0.500 to 1.000 over 2 runs." in lines
    assert "Model tokens: 20 in, 10 out over 2 parses that called the model." in lines
    assert "Tag csv: 2 of 2 case-runs pass." in lines
    assert "Tag image: 1 of 2 case-runs pass." in lines
    assert any(line.startswith("Code hash: ") for line in lines)


@pytest.mark.req("REQ-24")
def test_a_replay_run_names_replay_as_the_digest() -> None:
    assert model_digest(REPLAY) == REPLAY


@pytest.mark.req("REQ-23")
def test_the_digest_comes_from_the_local_tags_list() -> None:
    tags = {"models": [{"name": "other:1", "digest": "d1"}, {"name": "qwen3.5:latest", "digest": "d2"}]}
    assert model_digest("qwen3.5:latest", lambda: tags) == "d2"
    assert model_digest("absent:1", lambda: tags) == "unknown"


@pytest.mark.req("REQ-23")
def test_a_failed_tags_call_gives_unknown() -> None:
    def broken() -> dict[str, object]:
        raise OSError("no server")

    assert model_digest("qwen3.5:latest", broken) == "unknown"


@pytest.mark.req("REQ-30")
def test_the_notes_hold_the_case_level_statistics() -> None:
    lines = app_notes(_report("m1", [[True, False]]), _cases(), lambda _: "sha256:abc", ())
    assert "Runs: 1 run, not a result. Run RUNS=5 for pass^k and the flips." in lines
    assert "Case b: 0 of 1 runs pass (95% CI 0.00-0.79)." in lines


@pytest.mark.req("REQ-27")
def test_the_notes_give_the_p95_of_the_model_parse_time() -> None:
    lines = app_notes(_report("m1", [[True, True], [True, True]]), _cases(), lambda _: "sha256:abc", ())
    assert "p95 model parse: 0.2 s over 2 parses." in lines
