"""Read-only MCP resources: banks, recipes, recent runs and run/job metadata. Each returns a JSON string.

The ``public_error`` import is for the tools. Without a runs table, the resource reports no runs.
"""

from __future__ import annotations

import functools
import json
import logging
import sqlite3
from collections.abc import Callable
from pathlib import Path
from typing import Any

from adapters.telemetry.sqlite import open_read_only
from application.ports import BankRegistry, GetRunMetadata, RecipeStore
from application.public_view import public_error as public_error
from application.public_view import public_metadata
from application.untrusted import MAX_CELL_CHARS, fence_text, mask_numbers
from domain.errors import OcrReaderError

log = logging.getLogger("ocr_reader.mcp")

RECENT_RUNS = 20
NOT_FOUND_HINT = "Check the id."
MAX_RECIPES = 200
MAX_COLUMNS = 40
MAX_LABEL_CHARS = MAX_CELL_CHARS


def dumps(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, default=str)


def not_found(message: str) -> str:
    return dumps({"error": {"code": "not_found", "message": message, "hint": NOT_FOUND_HINT, "retryable": False}})


def guarded(fn: Callable[..., str]) -> Callable[..., str]:
    """An unexpected failure becomes a plain error body: the server would send the exception's text, host path too."""

    @functools.wraps(fn)
    def wrapper(*args: Any, **kwargs: Any) -> str:
        try:
            return fn(*args, **kwargs)
        except Exception:
            log.exception("unexpected error in MCP resource %s", fn.__name__)
            return dumps({"error": OcrReaderError("Unexpected error.").to_dict()})

    return wrapper


def banks_json(banks: BankRegistry) -> str:
    rows = [
        {
            "name": b.name,
            "country": b.country,
            "bic": b.bic,
            "currency": b.currency,
            "names": b.names,
            "headers": b.headers,
        }
        for b in banks.rules()
    ]
    return dumps({"banks": rows})


def _label(text: str) -> str:
    """Column labels and bank names may come from a document: cleaned and masked like prompt text, then capped."""
    return mask_numbers(fence_text(text, "untrusted_label"))[:MAX_LABEL_CHARS]


def recipes_json(recipes: RecipeStore) -> str:
    """Id, origin, bank, kind and columns. Samples, descriptions, phrases and folders stay on the server."""
    found = recipes.list()
    rows = [
        {
            "id": r.id,
            "origin": r.origin,
            "bank": _label(r.bank) if r.bank else None,
            "kind": r.fingerprint.kind,
            "columns": [{"source": _label(c.source), "field": c.field} for c in r.columns[:MAX_COLUMNS]],
        }
        for r, _, _ in found[:MAX_RECIPES]
    ]
    return dumps({"recipes": rows, "total": len(found)})


class RunDb:
    """Read-only view of the SQLite run store (a short connection per call); every method copes with a missing DB."""

    def __init__(self, path: Path | None) -> None:
        self.path = path

    def _query(self, sql: str, args: tuple[Any, ...] = ()) -> list[sqlite3.Row]:
        if self.path is None or not self.path.exists():
            return []
        try:
            conn = open_read_only(self.path)
        except sqlite3.Error:
            return []
        try:
            return conn.execute(sql, args).fetchall()
        except sqlite3.Error:
            return []
        finally:
            conn.close()

    def recent_json(self, limit: int = RECENT_RUNS) -> str:
        rows = self._query(
            "SELECT run_id, job_id, created, status, error_code, filename, file_type, bank, rows, straight_through,"
            " total_s FROM runs ORDER BY created DESC LIMIT ?",
            (limit,),
        )
        runs = [dict(r) for r in rows]
        for r in runs:
            r["straight_through"] = bool(r["straight_through"])
        rate = round(sum(r["straight_through"] for r in runs) / len(runs), 4) if runs else None
        return dumps({"runs": runs, "straight_through_rate": rate, "window": limit})

    def job_metadata_json(self, job_id: str) -> str:
        rows = self._query("SELECT metadata_json FROM runs WHERE job_id = ? ORDER BY created DESC LIMIT 1", (job_id,))
        if not rows or not rows[0][0]:
            return not_found(f"No stored run for job {job_id}.")
        try:
            return dumps(public_metadata(json.loads(rows[0][0])))
        except ValueError:
            return not_found(f"No readable stored run for job {job_id}.")


def run_metadata_json(runs: GetRunMetadata, run_id: str) -> str:
    run = runs.get_run(run_id)
    return dumps(public_metadata(run)) if run is not None else not_found(f"No stored run {run_id}.")
