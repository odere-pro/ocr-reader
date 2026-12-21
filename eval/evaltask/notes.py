from __future__ import annotations

import math
from collections.abc import Callable, Iterable, Sequence

from devkit_evals.cases import Case
from devkit_evals.runner import EvalReport

from evaltask.provenance import SEEN, allowed_digest, allowed_line, digest_line, model_digest
from evaltask.stamp import stamp_lines
from evaltask.stats import stat_lines
from evaltask.task import ROOT

KIND_TAGS = frozenset({"model", "no_model", "recipe", "injection"})
FIXED_LINES = (
    "Cost: no price; the model runs on this computer.",
    "One row of calls.jsonl is one parse that called the model: its token sums and its model time.",
    "Graders: code only. A failed check holds counts and error codes, never document text.",
)


def _spread(report: EvalReport) -> str:
    rates = [sum(r.passed for r in run) / len(run) for run in report.model.runs if run]
    if not rates:
        return "Pass rate per run: no data."
    mean = sum(rates) / len(rates)
    return f"Pass rate per run: mean {mean:.3f}, spread {min(rates):.3f} to {max(rates):.3f} over {len(rates)} runs."


def _tokens(report: EvalReport) -> str:
    calls = [c for run in report.model.runs for r in run for c in r.calls]
    tokens_in, tokens_out = sum(c.input_tokens for c in calls), sum(c.output_tokens for c in calls)
    return f"Model tokens: {tokens_in} in, {tokens_out} out over {len(calls)} parses that called the model."


def _p95(report: EvalReport) -> str:
    times = sorted(c.latency_ms for run in report.model.runs for r in run for c in r.calls)
    if not times:
        return "p95 model parse: no model calls."
    rank = max(math.ceil(0.95 * len(times)) - 1, 0)
    return f"p95 model parse: {times[rank] / 1000:.1f} s over {len(times)} parses."


def _tags(report: EvalReport, cases: Sequence[Case]) -> list[str]:
    tag_of = {c.id: next((t for t in c.tags if t not in KIND_TAGS), "other") for c in cases}
    order = sorted({tag_of[i] for i in report.model.case_ids if i in tag_of})
    lines = []
    for tag in order:
        rows = [r for run in report.model.runs for r in run if tag_of.get(r.case_id) == tag]
        lines.append(f"Tag {tag}: {sum(r.passed for r in rows)} of {len(rows)} case-runs pass.")
    return lines


def app_notes(
    report: EvalReport,
    cases: Sequence[Case],
    digest: Callable[[str], str] = model_digest,
    seen: Iterable[str] = SEEN,
) -> list[str]:
    allowed = allowed_line(allowed_digest())
    head = [*stamp_lines(ROOT), digest_line(seen, lambda: digest(report.info.model)), *([allowed] if allowed else [])]
    stats = [_spread(report), *stat_lines(report), _tokens(report), _p95(report)]
    return [*head, *stats, *FIXED_LINES, *_tags(report, cases)]
