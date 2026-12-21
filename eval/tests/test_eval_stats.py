from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest
from devkit_evals.runner import CaseRun, Count, EvalReport, RunInfo, TaskResult

from evaltask.stats import main, mark_one_run, stat_lines

ONE_RUN = """- Cases: 56 (16 held-out test, 40 dev), 1 runs each
- pass^1: 0.839
| pass_k | REQ-30 | report | 0.839 | REPORT |
| pass_rate | REQ-30 | report | 0.839 = 47 of 56 (95% CI 0.72-0.91) | REPORT |
"""


def _report(passes: list[list[bool]], exact: list[list[bool]] | None = None) -> EvalReport:
    exact = exact or passes
    runs = tuple(
        tuple(
            CaseRun(cid, n, ok, (), {"row_f1_model": Count(4 if good else 3, 4)}, 0.1)
            for cid, ok, good in zip(("a", "b"), run, flags, strict=True)
        )
        for n, (run, flags) in enumerate(zip(passes, exact, strict=True), start=1)
    )
    info = RunInfo("ocr-reader", datetime(2026, 12, 16, tzinfo=UTC), "m1", "local", "v1", "eval", len(runs))
    return EvalReport(info, TaskResult("model", ("a", "b"), runs, {}), None, ())


@pytest.mark.req("REQ-30")
def test_each_case_gets_a_wilson_interval_over_its_runs() -> None:
    lines = stat_lines(_report([[True, True], [True, False]]))
    assert "Case b: 1 of 2 runs pass (95% CI 0.09-0.91)." in lines
    assert not any(line.startswith("Case a:") for line in lines)
    assert "pass^2: 0.500. Flips: 1 of 2 cases pass in some runs, not all." in lines


@pytest.mark.req("REQ-30")
def test_the_row_metric_gets_an_interval_over_cases_not_rows() -> None:
    lines = stat_lines(_report([[True, True], [True, True]], exact=[[True, False], [True, True]]))
    assert "Case level row_f1_model: 1 of 2 cases exact in all runs (95% CI 0.09-0.91)." in lines


@pytest.mark.req("REQ-30")
def test_one_run_is_marked_not_a_result() -> None:
    lines = stat_lines(_report([[True, False]]))
    assert "Runs: 1 run, not a result. Run RUNS=5 for pass^k and the flips." in lines
    assert not any(line.startswith("pass^") for line in lines)


@pytest.mark.req("REQ-30")
def test_the_results_file_of_one_run_shows_no_pass_k_value() -> None:
    marked = mark_one_run(ONE_RUN)
    assert "- Cases: 56 (16 held-out test, 40 dev), 1 run each: 1 run, not a result" in marked
    assert "- pass^1: 1 run, not a result" in marked
    assert "| pass_k | REQ-30 | report | 1 run, not a result | REPORT |" in marked
    assert "0.839 = 47 of 56" in marked
    five = ONE_RUN.replace("1 runs each", "5 runs each").replace("pass^1", "pass^5")
    assert mark_one_run(five) == five


@pytest.mark.req("REQ-30")
def test_the_command_marks_the_results_file_in_place(tmp_path: Path) -> None:
    results = tmp_path / "RESULTS.md"
    results.write_text(ONE_RUN, encoding="utf-8")
    assert main([str(results)]) == 0
    assert "- pass^1: 1 run, not a result" in results.read_text(encoding="utf-8")
