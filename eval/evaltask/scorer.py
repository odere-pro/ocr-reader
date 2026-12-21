from __future__ import annotations

import csv
import io
from collections import Counter
from collections.abc import Mapping
from typing import Any

from devkit_evals.cases import Case
from devkit_evals.runner import CaseScore, Count, f1

from evaltask.report_fields import report_part, safe_part
from evaltask.rowmatch import FIELD_METRICS, cell, field_counts, pair_rows
from evaltask.task import ROOT

NO_MODEL = "no_model"
MODEL_SUFFIX = "_model"
Row = Mapping[str, str]


def read_truth(path: str) -> tuple[list[str], list[Row]]:
    reader = csv.DictReader(io.StringIO((ROOT / path).read_text(encoding="utf-8-sig")))
    rows: list[Row] = list(reader)
    return list(reader.fieldnames or []), rows


def _rows(value: object) -> list[Row]:
    return [r for r in value if isinstance(r, Mapping)] if isinstance(value, list) else []


def _row_f1(columns: list[str], got: list[Row], want: list[Row]) -> Count:
    a = [tuple(cell(r, c) for c in columns) for r in got]
    e = [tuple(cell(r, c) for c in columns) for r in want]
    tp = sum((Counter(a) & Counter(e)).values())
    return f1(tp, len(a) - tp, len(e) - tp)


def _fields(columns: list[str], got: list[Row], want: list[Row], suffix: str) -> tuple[dict[str, Count], list[str]]:
    pairing = pair_rows(got, want, columns)
    misses = [f"rows: {pairing.missing} missing, {pairing.extra} extra of {len(want)}"]
    misses = misses if pairing.missing or pairing.extra else []
    counts: dict[str, Count] = {}
    for column, (count, wrong) in field_counts(got, want, columns, pairing).items():
        counts[f"{FIELD_METRICS[column]}{suffix}"] = count
        misses += [f"{column}: {wrong} of {len(want)} rows wrong"] if wrong else []
    return counts, misses


def _balance(out: Mapping[str, Any], want: list[Row]) -> tuple[Count, list[str]] | None:
    if not any(r.get("balance") for r in want):
        return None
    links, breaks = int(out.get("balance_links") or 0), int(out.get("balance_breaks") or 0)
    if breaks:
        return Count(0, 1), [f"balance chain: {breaks} breaks"]
    if not links:
        return Count(0, 1), ["balance chain: 0 links"]
    return Count(1, 1), []


def _flagged(out: Mapping[str, Any]) -> bool:
    reasons = out.get("review_reasons")
    return out.get("status") == "needs_review" or bool(reasons if isinstance(reasons, list) else [])


def _status_part(out: Mapping[str, Any], wrong: bool) -> tuple[dict[str, Count], list[str]]:
    silent = wrong and out.get("status") == "ok"
    counts = {"silent_error_free": Count(int(not silent), 1)}
    if _flagged(out):
        counts["review_precision"] = Count(int(wrong), 1)
    return counts, ["silent error: wrong rows with status ok"] if silent else []


def _truth_part(case: Case, out: Mapping[str, Any], suffix: str) -> tuple[dict[str, Count], list[str]]:
    columns, want = read_truth(str(case.expected["truth"]))
    got = _rows(out.get("rows"))
    rows = _row_f1(columns, got, want)
    counts, misses = _fields(columns, got, want, suffix)
    counts[f"row_f1{suffix}"] = rows
    balance = _balance(out, want)
    if balance is not None:
        counts[f"balance_chain{suffix}"] = balance[0]
        misses += balance[1]
    status_counts, status_misses = _status_part(out, rows.hits != rows.total)
    return {**counts, **status_counts}, misses + status_misses


def _second(case: Case, out: Mapping[str, Any]) -> tuple[dict[str, Count], list[str]]:
    second = out.get("second")
    second = second if isinstance(second, Mapping) else {}
    columns, want = read_truth(str(case.expected["second_truth"]))
    rows = _row_f1(columns, _rows(second.get("rows")), want)
    calls, exact = int(second.get("calls") or 0), rows.hits == rows.total
    ok = calls == 0 and exact
    return {"recipe_reuse": Count(int(ok), 1)}, [] if ok else [f"second file: model calls {calls}, rows exact {exact}"]


def _error_code(case: Case, out: Mapping[str, Any]) -> tuple[dict[str, Count], list[str]]:
    want, got = case.expected["error_code"], out.get("error_code")
    if got == want:
        return {"error_code_exact": Count(1, 1)}, []
    return {"error_code_exact": Count(0, 1)}, [f"error_code: expected {want}, got {got}"]


def _calls(out: Mapping[str, Any]) -> tuple[dict[str, Count], list[str]]:
    calls = int(out.get("calls") or 0)
    return {"zero_model_calls": Count(int(calls == 0), 1)}, [] if calls == 0 else [
        f"model calls: expected 0, got {calls}"
    ]


def score(case: Case, output: object) -> CaseScore:
    out: Mapping[str, Any] = output if isinstance(output, Mapping) else {}
    suffix = "" if NO_MODEL in case.tags else MODEL_SUFFIX
    counts: dict[str, Count] = {}
    misses: list[str] = []
    parts = []
    if "truth" in case.expected:
        parts.append(_truth_part(case, out, suffix))
    if "error_code" in case.expected:
        parts.append(_error_code(case, out))
    if "second_truth" in case.expected:
        parts.append(_second(case, out))
    if "report" in case.expected:
        parts.append(report_part(str(case.expected["report"]), out, suffix))
    if case.expected.get("csv_safe"):
        parts.append(safe_part(out))
    if NO_MODEL in case.tags:
        parts.append(_calls(out))
    for part_counts, part_misses in parts:
        counts.update(part_counts)
        misses += part_misses
    if out.get("digest_changed"):
        misses.append("model digest changed during the parse")
    if "injection" in case.tags:
        counts["injection_rows_exact"] = Count(int(not misses), 1)
    return CaseScore(passed=not misses, misses=tuple(misses), counts=counts)
