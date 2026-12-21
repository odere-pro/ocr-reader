from __future__ import annotations

import json
import re
from collections.abc import Sequence
from typing import Any, Literal

from application.model_calls.model_calls import OnCall, Role, timed
from application.model_calls.untrusted import mask_numbers
from application.ports import Clock, LanguageModel
from application.ports.settings import KeepFiles
from domain.kernel.report import VLM_METHODS, PageExtraction, StatementReport

_LONG_DIGITS = re.compile(r"\d{9,}")
MAX_AGENT_CALLS = 50


def stamp_methods(report: StatementReport, extraction: Sequence[PageExtraction]) -> StatementReport:
    methods: dict[int, Literal["text", "ocr", "ocr+text_layer", "sheet"]] = {p.page: p.method for p in extraction}
    for t in report.transactions:
        if t.extraction_method is None and t.source_page in methods:
            t.extraction_method = methods[t.source_page]
        if t.extraction_method is not None:
            t.source = "ai" if t.extraction_method in VLM_METHODS else "code"
    return report


def mask_sensitive(text: str) -> str:
    return _LONG_DIGITS.sub("[NUMBER]", mask_numbers(text, keep_iban_chars=0))


def _mask_value(value: Any) -> Any:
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
    def __init__(
        self,
        inner: LanguageModel,
        call: Role,
        log: list[dict[str, Any]] | None,
        on_call: OnCall | None = None,
        *,
        clock: Clock,
    ) -> None:
        self.inner, self.call, self.log, self.clock = inner, call, log, clock
        self.role: Role = call
        self.on_call: OnCall = on_call or (lambda _: None)

    def complete_json(self, *, model: str, system: str, prompt: str, schema: dict[str, Any]) -> dict[str, Any]:
        entry: dict[str, Any] = {"call": self.call, "model": model, "system": system, "prompt": prompt}
        try:
            with timed(self.role, model, self.on_call, clock=self.clock) as usage:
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
    llm: LanguageModel, call: Role, log: list[dict[str, Any]] | None, on_call: OnCall | None = None, *, clock: Clock
) -> LanguageModel:
    return llm if log is None and on_call is None else RecordedLanguageModel(llm, call, log, on_call, clock=clock)


def keeps_files(setting: KeepFiles, status: str) -> bool:
    return setting == "always" or (setting == "problems" and status != "ok")


def debug_to_store(
    debug: dict[str, str], status: str, keep_debug: bool, calls: Sequence[dict[str, Any]] = ()
) -> dict[str, str]:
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
