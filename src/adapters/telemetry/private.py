"""A run store that holds no document content: what it writes is picked by name, so a new field stays out.

For a container, whose database is a plain file on a volume. Masking is not enough there: gate details quote payees,
dates and amounts."""

from __future__ import annotations

import re
from functools import cache
from typing import Any, Protocol

from adapters.banks.toml_registry import TomlBankRegistry
from application.untrusted import mask_numbers

EVENT_FIELDS = frozenset(
    {"stage", "seconds", "status", "error_code", "rows", "data_verified", "straight_through", "recipe", "method"}
    | {"confidence", "size", "trace_id", "origin", "page", "pages_done", "pages_total"}
    | {"scope", "events", "runs", "pages", "wiped"}
    | {"role", "model", "tokens_in", "tokens_out", "outcome"}
)
MAX_ITEMS, MAX_GATES = 500, 40
_NAME = re.compile(r"[A-Za-z0-9ÅÄÖåäö_.:+ /()-]{0,80}")
_HEX = re.compile(r"[0-9a-f]{16}")
_STAGES = ("read", "extract", "transform")
_TOP = ("created", "status", "error_code", "trace_id", "interface", "schema_version")
_INPUT = ("file_type", "mime", "size_bytes", "pages")
_BANK = ("name", "key", "country", "confidence", "method")
_PAGE = ("page", "method", "model", "seconds", "attempts", "tables", "rows")
_RECIPE = ("id", "origin", "method", "saved", "revisions")
_QUALITY = (
    *("straight_through", "data_verified", "bank_known", "rows", "parse_errors", "error_rate", "skipped_lines"),
    *("failed_pages", "estimated_quality", "accuracy"),
)
_MODELS = ("model", "used", "calls", "tokens_in", "tokens_out", "seconds", "pages_vlm", "execution_path")
_ENVIRONMENT = ("os", "python", "tool_version", "ollama_version", "offline_guard")


class RunStore(Protocol):
    def emit(self, event: str, **fields: Any) -> None: ...

    def record_run(self, meta: dict[str, Any]) -> None: ...

    def add_run(self, meta: dict[str, Any]) -> bool: ...


def _text(value: Any) -> Any:
    """A kept string is a name or a code: short, plain, and never a long number. Anything else becomes empty."""
    if isinstance(value, list):
        return [_text(v) for v in value[:MAX_ITEMS]]
    if isinstance(value, str) and not (_NAME.fullmatch(value) and mask_numbers(value) == value):
        return ""
    return value


def _pick(source: Any, names: tuple[str, ...]) -> dict[str, Any]:
    return {k: _text(source[k]) for k in names if k in source} if isinstance(source, dict) else {}


def _ids(meta: dict[str, Any]) -> dict[str, Any]:
    """Ids are hex by construction, so a long run of digits in one is no account number."""
    return {k: v for k in ("job_id", "run_id") if isinstance(v := meta.get(k), str) and _HEX.fullmatch(v)}


def _bank(bank: Any) -> dict[str, Any]:
    """A bank's name only when it is a registered one: a printed name is document text."""
    out = _pick(bank, _BANK)
    return out if out.get("name") in _registered() else out | {"name": None, "key": None}


@cache
def _registered() -> frozenset[str]:
    return frozenset(r.name for r in TomlBankRegistry().rules())


def without_content(meta: dict[str, Any]) -> dict[str, Any]:
    """Run metadata with names, counts, codes and times only."""
    q = meta.get("quality") or {}
    timings = meta.get("timings") or {}
    check, dates = q.get("balance_check"), q.get("date_check")
    gates = [_pick(g, ("name", "passed", "applicable")) for g in (q.get("gates") or [])[:MAX_GATES]]
    return (
        _pick(meta, _TOP)
        | {"run_id": "", "job_id": ""}
        | _ids(meta)
        | {
            "input": {"filename": "", **_pick(meta.get("input"), _INPUT)},
            "bank": _bank(meta.get("bank")),
            "models": _pick(meta.get("models"), _MODELS),
            "timings": _pick(timings, ("total_s",)) | {"stages": _pick(timings.get("stages"), _STAGES)},
            "extraction": [{**_pick(p, _PAGE), "warnings": []} for p in (meta.get("extraction") or [])[:MAX_ITEMS]],
            "recipe": _pick(meta.get("recipe"), _RECIPE),
            "quality": _pick(q, _QUALITY)
            | {
                "balance_check": _pick(check, ("links", "breaks", "pass_rate")),
                "date_check": _pick(dates, ("checked", "flagged")),
                "gates": gates,
                "review_reasons": [g["name"] for g in gates if g.get("passed") is False and g.get("name")],
            },
            "environment": _pick(meta.get("environment"), _ENVIRONMENT),
        }
    )


class ContentFreeRunStore:
    """``EventSink`` + ``RunRecorder`` decorator."""

    def __init__(self, inner: RunStore) -> None:
        self.inner = inner

    def emit(self, event: str, **fields: Any) -> None:
        ids = {k: fields.get(k) for k in ("run_id", "job_id")}
        self.inner.emit(event, **ids, **{k: v for k, v in fields.items() if k in EVENT_FIELDS})

    def record_run(self, meta: dict[str, Any]) -> None:
        self.inner.record_run(without_content(meta))

    def add_run(self, meta: dict[str, Any]) -> bool:
        return self.inner.add_run(without_content(meta))
