from __future__ import annotations

import asyncio
import csv
import io
import json
import tempfile
from pathlib import Path
from typing import Any

from devkit_evals.calls import CallStat, Traced
from devkit_evals.cases import Case
from devkit_evals.selection import Selection

from adapters.models.replay import ReplayLanguageModel, ReplayOCR
from application.pipeline import ParseStatementService
from domain.kernel.errors import ModelCallFailed
from evaltask.synthetic import TRUTH_HEADER
from ocr_reader import ParseOptions, ParseRequest, ParseResult, ReaderConfig, build_service

ROOT = Path(__file__).resolve().parents[2]
REPLAY = "replay"


class ScriptedModel:
    def __init__(self, answers: list[dict[str, Any]]) -> None:
        self.answers = list(answers)

    def complete_json(self, *, model: str, system: str, prompt: str, schema: dict[str, Any]) -> dict[str, Any]:
        if not self.answers:
            raise ModelCallFailed("no scripted answer left")
        return self.answers.pop(0)


def config_for(model: str, tmp: Path) -> ReaderConfig:
    return ReaderConfig(
        model=model,
        out_dir=tmp,
        recipes_dir=tmp / "recipes",
        offline_guard=True,
        ocr_retries=model != REPLAY,
        record_runs=False,
        keep_files="never",
    )


def _replay_models(case: Case) -> tuple[Any, Any]:
    cassette, answers = case.input.get("cassette"), case.input.get("answers")
    if cassette:
        return ReplayOCR.from_job(ROOT / cassette), ReplayLanguageModel.from_job(ROOT / cassette)
    scripted = json.loads((ROOT / answers).read_text(encoding="utf-8")) if answers else []
    return ReplayOCR({}), ScriptedModel(scripted)


def _service(case: Case, model: str, tmp: Path) -> ParseStatementService:
    if model == REPLAY:
        ocr, llm = _replay_models(case)
        return build_service(config_for(REPLAY, tmp), ocr=ocr, llm=llm)
    return build_service(config_for(model, tmp))


def _rows(result: ParseResult) -> list[dict[str, str]]:
    return [{k: row.get(k) or "" for k in TRUTH_HEADER} for row in csv.DictReader(io.StringIO(result.csv))]


def _summary(result: ParseResult) -> dict[str, Any]:
    m = result.metadata
    balance = m.quality.balance_check
    return {
        "status": m.status,
        "error_code": m.error_code,
        "calls": m.models.calls,
        "rows": _rows(result) if result.ok else [],
        "balance_links": balance.links,
        "balance_breaks": balance.breaks,
    }


def _stat(result: ParseResult, model: str) -> CallStat:
    m = result.metadata.models
    return CallStat(model, m.tokens_in, m.tokens_out, int(m.seconds * 1000), result.metadata.status == "failed")


def _parse(service: ParseStatementService, path: str) -> ParseResult:
    request = ParseRequest(path=ROOT / path, options=ParseOptions(use_cache=False), interface="library")
    return service.parse(request)


def parse_case(case: Case, model: str) -> Traced:
    with tempfile.TemporaryDirectory(prefix="ocr-eval-") as tmp:
        service = _service(case, model, Path(tmp))
        results = [_parse(service, str(case.input["file"]))]
        out = _summary(results[0])
        second = case.input.get("second_file")
        if second:
            results.append(_parse(service, str(second)))
            out["second"] = _summary(results[1])
    calls = tuple(_stat(r, model) for r in results if r.metadata.models.calls)
    return Traced(out, calls)


async def run_parse(case: Case, selection: Selection) -> Traced:
    if len(selection.refs) != 1:
        raise ValueError("the eval task runs one model; give --model")
    return await asyncio.to_thread(parse_case, case, selection.refs[0])
