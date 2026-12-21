from __future__ import annotations

import csv
import io
import json
from collections.abc import Mapping
from datetime import date
from decimal import Decimal
from typing import Any

from devkit_evals.runner import Count

from domain.kernel.report import StatementReport
from domain.kernel.values import money
from evaltask.synthetic import ROOT

FIELDS = ("account_number", "currency", "period_start", "period_end", "opening_balance", "closing_balance")
TEXT_COLUMNS = ("transaction_id", "description", "counterparty", "reference", "bank", "account", "source_file")
FORMULA_LEAD = ("=", "+", "-", "@", "\t", "\r")
UNSAFE = "csv_safe: a text cell runs as a formula"


def _text(value: str | date | Decimal | None) -> str:
    if value is None:
        return ""
    if isinstance(value, Decimal):
        return f"{money(value):f}"
    return value.isoformat() if isinstance(value, date) else value


def report_fields(report: StatementReport) -> dict[str, str]:
    values = {
        "account_number": report.account.number,
        "currency": report.currency,
        "period_start": report.period_start,
        "period_end": report.period_end,
        "opening_balance": report.opening_balance,
        "closing_balance": report.closing_balance,
    }
    return {name: _text(value) for name, value in values.items()}


def csv_safe(text: str) -> bool:
    rows = csv.DictReader(io.StringIO(text))
    return not any((row.get(column) or "").startswith(FORMULA_LEAD) for row in rows for column in TEXT_COLUMNS)


def report_part(path: str, out: Mapping[str, Any], suffix: str) -> tuple[dict[str, Count], list[str]]:
    want = json.loads((ROOT / path).read_text(encoding="utf-8"))
    got = out.get("report") or {}
    right = sum(str(got.get(name, "")) == str(want.get(name, "")) for name in FIELDS)
    return {f"report_fields_exact{suffix}": Count(right, len(FIELDS))}, []


def safe_part(out: Mapping[str, Any]) -> tuple[dict[str, Count], list[str]]:
    safe = out.get("csv_safe") is True
    return {"csv_safe": Count(int(safe), 1)}, [] if safe else [UNSAFE]
