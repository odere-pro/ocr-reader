from __future__ import annotations

import re
import sys
from pathlib import Path

from devkit_evals.metrics import pass_at_k_all, wilson
from devkit_evals.runner import CaseRun, EvalReport

ROW_METRICS = ("row_f1", "row_f1_model")
ONE_RUN = "1 run, not a result"
ONE_RUN_LINE = f"Runs: {ONE_RUN}. Run RUNS=5 for pass^k and the flips."
MARKS = (
    (re.compile(r"^(- Cases: .*), 1 runs each$", re.M), rf"\1, 1 run each: {ONE_RUN}"),
    (re.compile(r"^(- pass\^1: ).*$", re.M), rf"\g<1>{ONE_RUN}"),
    (re.compile(r"^(\| pass_k \|[^|]*\|[^|]*\| )[^|]*( \|)", re.M), rf"\g<1>{ONE_RUN}\2"),
)


def _interval(hits: int, n: int) -> str:
    low, high = wilson(hits, n)
    return f"95% CI {low:.2f}-{high:.2f}"


def _by_case(report: EvalReport) -> list[list[CaseRun]]:
    return [[run[i] for run in report.model.runs] for i in range(len(report.model.case_ids))]


def _case_lines(cases: list[list[CaseRun]]) -> list[str]:
    lines = []
    for runs in cases:
        hits = sum(r.passed for r in runs)
        if hits < len(runs):
            lines.append(f"Case {runs[0].case_id}: {hits} of {len(runs)} runs pass ({_interval(hits, len(runs))}).")
    return lines


def _exact(run: CaseRun, metric: str) -> bool:
    count = run.counts[metric]
    return count.hits == count.total


def _row_lines(cases: list[list[CaseRun]]) -> list[str]:
    lines = []
    for metric in ROW_METRICS:
        scored = [runs for runs in cases if all(metric in r.counts for r in runs)]
        if scored:
            hits = sum(all(_exact(r, metric) for r in runs) for runs in scored)
            lines.append(
                f"Case level {metric}: {hits} of {len(scored)} cases exact in all runs "
                f"({_interval(hits, len(scored))})."
            )
    return lines


def _runs_line(report: EvalReport, cases: list[list[CaseRun]]) -> str:
    k = len(report.model.runs)
    if k < 2 or not cases:
        return ONE_RUN_LINE
    value = pass_at_k_all([[r.passed for r in run] for run in report.model.runs], k)
    flips = sum(0 < sum(r.passed for r in runs) < k for runs in cases)
    return f"pass^{k}: {value:.3f}. Flips: {flips} of {len(cases)} cases pass in some runs, not all."


def stat_lines(report: EvalReport) -> list[str]:
    cases = _by_case(report)
    return [_runs_line(report, cases), *_row_lines(cases), *_case_lines(cases)]


def mark_one_run(text: str) -> str:
    if not MARKS[0][0].search(text):
        return text
    for pattern, replacement in MARKS:
        text = pattern.sub(replacement, text)
    return text


def main(argv: list[str]) -> int:
    for name in argv:
        path = Path(name)
        path.write_text(mark_one_run(path.read_text(encoding="utf-8")), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
