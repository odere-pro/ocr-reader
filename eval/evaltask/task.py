from __future__ import annotations

import asyncio
import csv
import io
import json
import tempfile
from collections.abc import Callable
from contextlib import nullcontext
from pathlib import Path
from typing import Any

from devkit_evals.calls import CallStat, Traced
from devkit_evals.cases import Case
from devkit_evals.selection import Selection

from adapters.models.digest import load_digests
from adapters.models.prompts import prompt_set_hash
from adapters.models.replay import ReplayLanguageModel, ReplayOCR, require_current
from application.pipeline import ParseStatementService
from domain.checks.export import plain_text
from domain.kernel.errors import ModelCallFailed
from evaltask.provenance import ROUTED, SEEN, allowed_digest, model_digest
from evaltask.record import record_case
from evaltask.report_fields import csv_safe, report_fields
from evaltask.routed import RoutedModels, SidecarStarter, eval_model, sidecar_process
from evaltask.synthetic import TRUTH_HEADER
from ocr_reader import ParseOptions, ParseRequest, ParseResult, ReaderConfig, build_service

ROOT = Path(__file__).resolve().parents[2]
REPLAY = "replay"
PROMPT_VERSION = f"prompts@{prompt_set_hash()}"
DigestReader = Callable[[str], str]


class ScriptedModel:
    def __init__(self, answers: list[dict[str, Any]]) -> None:
        self.answers = list(answers)

    def complete_json(self, *, model: str, system: str, prompt: str, schema: dict[str, Any]) -> dict[str, Any]:
        if not self.answers:
            raise ModelCallFailed("no scripted answer left")
        return self.answers.pop(0)


def config_for(model: str, tmp: Path, allow: str | None = None, *, record: bool = False) -> ReaderConfig:
    return ReaderConfig(
        model=model,
        model_digests={**load_digests(), model: allow} if allow else None,
        out_dir=tmp,
        recipes_dir=tmp / "recipes",
        offline_guard=True,
        ocr_retries=model != REPLAY,
        record_runs=False,
        keep_files="always" if record else "never",
    )


def _replay_models(case: Case) -> tuple[Any, Any]:
    cassette, answers = case.input.get("cassette"), case.input.get("answers")
    if cassette:
        require_current(ROOT / cassette, prompt_set_hash())
        return ReplayOCR.from_job(ROOT / cassette), ReplayLanguageModel.from_job(ROOT / cassette)
    scripted = json.loads((ROOT / answers).read_text(encoding="utf-8")) if answers else []
    return ReplayOCR({}), ScriptedModel(scripted)


def _service(case: Case, model: str, tmp: Path, routed: RoutedModels | None, record: bool) -> ParseStatementService:
    if model == REPLAY:
        ocr, llm = _replay_models(case)
        return build_service(config_for(REPLAY, tmp), ocr=ocr, llm=llm)
    if routed is not None:
        return build_service(config_for(model, tmp), ocr=routed.ocr, llm=routed.llm)
    return build_service(config_for(model, tmp, allowed_digest(), record=record))


def _rows(result: ParseResult) -> list[dict[str, str]]:
    return [{k: plain_text(row.get(k) or "") for k in TRUTH_HEADER} for row in csv.DictReader(io.StringIO(result.csv))]


def _summary(result: ParseResult) -> dict[str, Any]:
    m = result.metadata
    balance = m.quality.balance_check
    return {
        "status": m.status,
        "review_reasons": list(m.quality.review_reasons),
        "error_code": m.error_code,
        "calls": m.models.calls,
        "rows": _rows(result) if result.ok else [],
        "balance_links": balance.links,
        "balance_breaks": balance.breaks,
        "report": report_fields(result.report) if result.ok else {},
        "csv_safe": csv_safe(result.csv),
    }


def _stat(result: ParseResult, model: str) -> CallStat:
    m = result.metadata.models
    return CallStat(model, m.tokens_in, m.tokens_out, int(m.seconds * 1000), result.metadata.status == "failed")


def _parse(service: ParseStatementService, path: str, routed: RoutedModels | None) -> ParseResult:
    if routed is not None:
        routed.point_at(ROOT / path)
    request = ParseRequest(path=ROOT / path, options=ParseOptions(use_cache=False), interface="library")
    return service.parse(request)


def _results(case: Case, model: str, tmp: Path, sidecar: SidecarStarter, record: bool) -> list[ParseResult]:
    routed_id = eval_model(model)
    with sidecar(tmp) if routed_id else nullcontext(None) as socket_path:
        routed = RoutedModels(socket_path) if socket_path is not None else None
        service = _service(case, routed_id or model, tmp, routed, record)
        files = [str(case.input["file"]), *([str(case.input["second_file"])] if case.input.get("second_file") else [])]
        return [_parse(service, path, routed) for path in files]


def _digest_of(model: str, digest: DigestReader) -> str:
    return ROUTED if eval_model(model) else digest(model)


def parse_case(
    case: Case,
    model: str,
    *,
    sidecar: SidecarStarter = sidecar_process,
    digest: DigestReader = model_digest,
    record: bool = False,
) -> Traced:
    before = _digest_of(model, digest)
    with tempfile.TemporaryDirectory(prefix="ocr-eval-") as tmp:
        results = _results(case, model, Path(tmp), sidecar, record)
        if record:
            record_case(case, model, Path(tmp), before, ROOT)
    after = _digest_of(model, digest)
    SEEN.update({before, after})
    out = _summary(results[0])
    out["digest"] = before
    if after != before:
        out["digest_changed"] = True
    if len(results) > 1:
        out["second"] = _summary(results[1])
    calls = tuple(_stat(r, model) for r in results if r.metadata.models.calls)
    return Traced(out, calls)


async def run_parse(case: Case, selection: Selection) -> Traced:
    if len(selection.refs) != 1:
        raise ValueError("the eval task runs one model; give --model")
    return await asyncio.to_thread(parse_case, case, selection.refs[0])
