from __future__ import annotations

import json
import sqlite3
from collections.abc import Sequence
from typing import Any

INDENT = "  "
MAX_SUMMARY = 120
CALL_FIELDS = ("role", "page", "model", "tokens_in", "tokens_out", "seconds", "outcome")


def log_event(row: sqlite3.Row) -> dict[str, Any]:
    shown = {name: row[name] for name in ("id", "ts", "level", "event", "run_id", "job_id")}
    return shown | {"summary": summary_of(row["fields_json"]), "fields": readable(row["fields_json"])}


def summary_of(fields_json: str | None) -> str:
    try:
        fields = json.loads(fields_json or "{}")
    except (ValueError, RecursionError):
        fields = None
    if not isinstance(fields, dict):
        return (fields_json or "")[:MAX_SUMMARY]
    text = " ".join(f"{k}={v}" for k, v in fields.items() if k != "trace_id" and v is not None)
    flat = " ".join(text.split())
    return flat if len(flat) <= MAX_SUMMARY else flat[:MAX_SUMMARY] + "…"


def readable(text: str | None) -> str:
    try:
        return _value(json.loads(text or "{}"), "")
    except (ValueError, RecursionError):
        return text or ""


def pretty(text: str | None) -> str:
    try:
        return json.dumps(json.loads(text or "{}"), indent=2, ensure_ascii=False)
    except (ValueError, RecursionError):
        return text or ""


def model_calls(events: Sequence[sqlite3.Row] | Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    found = []
    for row in events:
        if row["event"] != "model.call":
            continue
        try:
            fields = json.loads(row["fields_json"])
        except (TypeError, ValueError, RecursionError):
            continue
        if not isinstance(fields, dict):
            continue
        found.append({"ts": row["ts"], **{k: fields.get(k) for k in CALL_FIELDS}})
    return found


def _value(value: Any, pad: str) -> str:
    if isinstance(value, dict):
        return _block("{", [f"{_plain(k)}: {_value(v, pad + INDENT)}" for k, v in value.items()], "}", pad)
    if isinstance(value, list):
        return _block("[", [_value(v, pad + INDENT) for v in value], "]", pad)
    if isinstance(value, str) and "\n" in value:
        return "".join(f"\n{pad}{INDENT}{line}" for line in value.splitlines())
    return _plain(value)


def _block(opening: str, items: list[str], closing: str, pad: str) -> str:
    if not items:
        return opening + closing
    inner = f",\n{pad}{INDENT}".join(items)
    return f"{opening}\n{pad}{INDENT}{inner}\n{pad}{closing}"


def _plain(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)
