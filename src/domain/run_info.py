"""Facts of one run in its metadata: the input file, the model calls, the timings, how each page was read."""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, PrivateAttr

ExecutionPath = Literal["deterministic", "vlm", "mixed"]


class ReportModel(BaseModel):
    model_config = ConfigDict(extra="forbid", ser_json_inf_nan="constants")


class InputInfo(ReportModel):
    filename: str
    file_type: str = Field(description="pdf, image, xlsx, xls, ods, html, csv, txt, camt053, ofx, mt940")
    mime: str | None = None
    size_bytes: int
    sha256: str
    pages: int | None = None
    sheets: list[str] = Field(default_factory=list)
    encoding: str | None = None
    delimiter: str | None = None


class ModelsInfo(ReportModel):
    model: str | None = Field(default=None, description="The one local model (vision + text).")
    used: list[str] = Field(default_factory=list, description="Models actually called in this job.")
    calls: int = Field(default=0, description="Calls the model got, failed ones included.")
    tokens_in: int = Field(default=0, description="Prompt tokens summed over all model calls (0 = not reported).")
    tokens_out: int = Field(default=0, description="Completion tokens summed over all model calls (0 = not reported).")
    seconds: float = Field(
        default=0.0, description="Wall time summed over all model calls, the wait for a free model included."
    )
    prompt_hash: str | None = Field(
        default=None,
        description="sha256[:16] of the vision system+user and text-agent prompt templates used (None: no model call).",
    )
    pages_vlm: int = Field(default=0, description="Pages read by the vision model (extraction method ocr*).")
    execution_path: ExecutionPath | None = Field(
        default=None,
        title="Execution route",
        description="deterministic = no page needed the model; vlm = every page did; mixed = both.",
    )
    _prompt_hashes: set[str] = PrivateAttr(default_factory=set)

    def add_prompt_hash(self, value: str | None) -> None:
        """Record one call's prompt hash; ``prompt_hash`` is that hash, or a hash of the sorted set when they differ."""
        if not value:
            return
        self._prompt_hashes.add(value)
        if len(self._prompt_hashes) == 1:
            self.prompt_hash = value
        else:
            self.prompt_hash = hashlib.sha256("+".join(sorted(self._prompt_hashes)).encode()).hexdigest()[:16]


class Timings(ReportModel):
    total_s: float = 0.0
    stages: dict[str, float] = Field(default_factory=dict, description="Seconds per stage.")
    per_page_s: list[float] = Field(default_factory=list)


class PageExtraction(ReportModel):
    page: int
    method: Literal["text", "ocr", "ocr+text_layer", "sheet"]
    model: str | None = None
    seconds: float = 0.0
    attempts: int = 1
    tables: int = 0
    rows: int = 0
    warnings: list[str] = Field(default_factory=list)


VLM_METHODS = ("ocr", "ocr+text_layer")


def execution_summary(extraction: Sequence[PageExtraction]) -> tuple[ExecutionPath | None, int]:
    """(execution_path, pages_vlm) from how each page was read; the path is None when no page was read."""
    vlm = sum(p.method in VLM_METHODS for p in extraction)
    if not extraction:
        return None, 0
    return ("deterministic" if vlm == 0 else "vlm" if vlm == len(extraction) else "mixed"), vlm


class EnvironmentInfo(ReportModel):
    os: str
    python: str
    tool_version: str
    ollama_version: str | None = None
    offline_guard: bool = True
    model_server: str | None = Field(
        default=None, description="Process that served the model port (checked to be local)."
    )
