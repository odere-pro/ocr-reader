from __future__ import annotations

import functools
import json
import logging
import sqlite3
from collections.abc import Callable
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import urlsplit

import yaml

from adapters.telemetry.sqlite import open_read_only
from application.ports import (
    BankRegistry,
    GetRunMetadata,
    PublicRunView,
    RecipeCatalog,
    RunDeadline,
    SurfaceInput,
    ValidateAccounts,
)
from domain.kernel.errors import OcrReaderError

log = logging.getLogger("ocr_reader.mcp")

RECENT_RUNS = 20
NOT_FOUND_HINT = "Check the id."
MAX_RECIPES = 200
MAX_COLUMNS = 40
MODEL_RECORD = Path(__file__).resolve().parents[3] / "docs" / "compliance" / "models.yaml"


class Views(PublicRunView, ValidateAccounts, SurfaceInput, RunDeadline, Protocol): ...


def dumps(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, default=str)


def not_found(message: str) -> str:
    return dumps({"error": {"code": "not_found", "message": message, "hint": NOT_FOUND_HINT, "retryable": False}})


def guarded(fn: Callable[..., str]) -> Callable[..., str]:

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


def _model_row(name: str, model: dict[str, Any], routes: dict[str, Any]) -> dict[str, Any]:
    route = routes.get(str(model.get("route")), {})
    return {
        "name": name,
        "route": model.get("route"),
        "use": route.get("use"),
        "host": urlsplit(str(route.get("base_url", ""))).hostname,
        "id": model.get("id"),
        "digest_set": bool(model.get("digest")),
    }


def models_json(path: Path = MODEL_RECORD) -> str:
    data = yaml.safe_load(path.read_text(encoding="utf-8")) if path.is_file() else None
    data = data or {}
    routes = data.get("routes") or {}
    rows = [_model_row(name, model, routes) for name, model in (data.get("models") or {}).items()]
    return dumps({"models": rows})


def recipes_json(recipes: RecipeCatalog, views: SurfaceInput) -> str:
    found = recipes.list()
    rows = [
        {
            "id": r.id,
            "origin": r.origin,
            "bank": views.untrusted_label(r.bank) if r.bank else None,
            "kind": r.fingerprint.kind,
            "columns": [{"source": views.untrusted_label(c.source), "field": c.field} for c in r.columns[:MAX_COLUMNS]],
        }
        for r, _, _ in found[:MAX_RECIPES]
    ]
    return dumps({"recipes": rows, "total": len(found)})


class RunDb:
    def __init__(self, path: Path | None, views: PublicRunView) -> None:
        self.path, self.views = path, views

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
            return dumps(self.views.public_metadata(json.loads(rows[0][0])))
        except ValueError:
            return not_found(f"No readable stored run for job {job_id}.")


def run_metadata_json(runs: GetRunMetadata, run_id: str, views: PublicRunView) -> str:
    run = runs.get_run(run_id)
    return dumps(views.public_metadata(run)) if run is not None else not_found(f"No stored run {run_id}.")
