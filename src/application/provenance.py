"""Row provenance and failure snapshots, kept out of the pipeline module.

``stamp_methods`` records on each transaction how its page was read. ``keeps_files`` decides if a run's raw upload and
debug files stay on disk. ``debug_to_store`` picks the model I/O files a kept job folder holds: on a failed run
regardless of ``keep_debug``, with IBANs and long digit runs masked, in the
``debug/page-NNN.md`` layout that ``ReplayOCR.from_job`` reads, so the failure can be replayed offline.

Text-model calls (bank identification, recipe drafting) go through ``recorded``, which appends each prompt and answer
to the list the caller passes (the job's ``agent_calls``); ``debug_to_store`` writes that list as
``debug/agent-NN.json`` (read by ``ReplayLanguageModel.from_job``). The log lives on the job, so a job that fails
before its outputs are written takes its calls with it; nothing carries over to another job on the same thread.
"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from typing import Any, Literal

from application.model_calls import OnCall, Role, timed
from application.ports import LanguageModel
from application.settings import KeepFiles
from application.untrusted import mask_numbers
from domain.report import VLM_METHODS, PageExtraction, StatementReport

_LONG_DIGITS = re.compile(r"\d{9,}")
MAX_AGENT_CALLS = 50
"""Bound on the agent calls one job logs."""


def stamp_methods(report: StatementReport, extraction: Sequence[PageExtraction]) -> StatementReport:
    """Fill ``extraction_method`` and ``source`` on each row from its page's extraction record.

    A row keeps an explicit method. ``source`` is ``"ai"`` when the vision model read the page, else ``"code"``.
    """
    methods: dict[int, Literal["text", "ocr", "ocr+text_layer", "sheet"]] = {p.page: p.method for p in extraction}
    for t in report.transactions:
        if t.extraction_method is None and t.source_page in methods:
            t.extraction_method = methods[t.source_page]
        if t.extraction_method is not None:
            t.source = "ai" if t.extraction_method in VLM_METHODS else "code"
    return report


def mask_sensitive(text: str) -> str:
    """IBANs, card numbers, personnummer and digit runs of 9 or more (account, personal and OCR numbers) masked."""
    return _LONG_DIGITS.sub("[NUMBER]", mask_numbers(text, keep_iban_chars=0))


def _mask_value(value: Any) -> Any:
    """``mask_sensitive`` on every string (and long integer) inside a JSON value; the structure stays valid JSON."""
    if isinstance(value, str):
        return mask_sensitive(value)
    if isinstance(value, bool) or value is None or isinstance(value, float):
        return value
    if isinstance(value, int):
        return value if len(str(abs(value))) < 9 else mask_sensitive(str(value))
    if isinstance(value, dict):
        return {k: _mask_value(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_mask_value(v) for v in value]
    return mask_sensitive(str(value))


class RecordedLanguageModel:
    """A ``LanguageModel`` that logs each call (system, prompt, and the answer or the error) into ``log`` and reports
    it to ``on_call``."""

    def __init__(
        self, inner: LanguageModel, call: Role, log: list[dict[str, Any]] | None, on_call: OnCall | None = None
    ) -> None:
        self.inner, self.call, self.log = inner, call, log
        self.role: Role = call
        self.on_call: OnCall = on_call or (lambda _: None)

    def complete_json(self, *, model: str, system: str, prompt: str, schema: dict[str, Any]) -> dict[str, Any]:
        entry: dict[str, Any] = {"call": self.call, "model": model, "system": system, "prompt": prompt}
        try:
            with timed(self.role, model, self.on_call) as usage:
                try:
                    out = self.inner.complete_json(model=model, system=system, prompt=prompt, schema=schema)
                finally:
                    usage.tokens(*(getattr(self.inner, "last_usage", None) or (None, None)))
        except Exception as exc:
            entry["error"], entry["error_type"] = str(exc), type(exc).__name__
            raise
        else:
            entry["response"] = out
            return out
        finally:
            if self.log is not None and len(self.log) < MAX_AGENT_CALLS and len(entry) > 4:
                self.log.append(entry)


def recorded(
    llm: LanguageModel, call: Role, log: list[dict[str, Any]] | None, on_call: OnCall | None = None
) -> LanguageModel:
    """``llm`` with its calls logged under ``call`` into ``log``, the job's ``agent_calls``, and reported to
    ``on_call``; with neither (a caller outside a job, e.g. an eval script) nothing is kept."""
    return llm if log is None and on_call is None else RecordedLanguageModel(llm, call, log, on_call)


def keeps_files(setting: KeepFiles, status: str) -> bool:
    """Whether a run with this final status leaves its raw upload and debug files in the job folder."""
    return setting == "always" or (setting == "problems" and status != "ok")


def debug_to_store(
    debug: dict[str, str], status: str, keep_debug: bool, calls: Sequence[dict[str, Any]] = ()
) -> dict[str, str]:
    """The job folder's debug files: page I/O plus ``calls`` (the job's agent log) as ``debug/agent-NN.json``."""
    failed = status == "failed"
    if not failed and not keep_debug:
        return {}
    files = {name: mask_sensitive(text) if failed else text for name, text in debug.items()}
    for i, entry in enumerate(calls, 1):
        files[f"debug/agent-{i:02d}.json"] = json.dumps(
            {**_mask_value(entry), "system": entry["system"]} if failed else entry,
            ensure_ascii=False,
            indent=2,
            default=str,
        )
    return files
