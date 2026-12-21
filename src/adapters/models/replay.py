from __future__ import annotations

import json
import re
import shutil
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from application.ports import OCRResult, PageImage, RepairContext
from domain.kernel.errors import ConfigurationError, ModelCallFailed, ModelUnavailable

_READING = re.compile(r"^(page|retry|native|band-\d+)-(\d+)\.md$")
PROVENANCE = "provenance.json"
REFRESH = "run make golden-refresh"


class StaleCassette(ConfigurationError):
    pass


def require_current(cassette: Path, prompt_set: str) -> dict[str, str]:
    path = cassette / PROVENANCE
    if not path.is_file():
        raise StaleCassette(f"{cassette.name} has no {PROVENANCE}: {REFRESH}")
    provenance = json.loads(path.read_text(encoding="utf-8"))
    recorded = provenance.get("prompt_set")
    if recorded != prompt_set:
        raise StaleCassette(
            f"{cassette.name} was recorded with prompt set {recorded}; the prompts are now {prompt_set}: {REFRESH}"
        )
    return provenance


def record_cassette(job_dir: Path, dest: Path, *, provenance: Mapping[str, str] | None = None) -> list[str]:
    (dest / "debug").mkdir(parents=True, exist_ok=True)
    if provenance is not None:
        (dest / PROVENANCE).write_text(json.dumps(dict(provenance), indent=2, sort_keys=True) + "\n", encoding="utf-8")
    saved = []
    for src in sorted((job_dir / "debug").glob("*")):
        if src.name.startswith(("page-", "agent-")) or _READING.match(src.name):
            shutil.copy2(src, dest / "debug" / src.name)
            saved.append(src.name)
    return saved


class ReplayOCR:
    def __init__(self, pages: dict[int, str], tagged: dict[tuple[int, str], str] | None = None) -> None:
        self.pages = pages
        self.tagged = tagged or {}

    @classmethod
    def from_job(cls, job_dir: Path) -> ReplayOCR:
        pages: dict[int, str] = {}
        tagged: dict[tuple[int, str], str] = {}
        for p in (job_dir / "debug").glob("*.md"):
            m = _READING.match(p.name)
            if m:
                text = p.read_text(encoding="utf-8")
                tagged[(int(m.group(2)), m.group(1))] = text
                if m.group(1) == "page":
                    pages[int(m.group(2))] = text
        return cls(pages, tagged)

    def transcribe(self, page: PageImage, *, model: str, repair_context: RepairContext | None = None) -> OCRResult:
        tag = getattr(page, "tag", None)
        text = self.tagged.get((page.number, tag)) if tag else None
        if text is None:
            text = self.pages.get(page.number)
        if text is None:
            raise ModelCallFailed(f"no saved markdown for page {page.number}")
        return OCRResult(markdown=text, model="replay", seconds=0.0)


class ReplayLanguageModel:
    def __init__(self, calls: list[dict[str, Any]]) -> None:
        self.calls = list(calls)

    @classmethod
    def from_job(cls, job_dir: Path) -> ReplayLanguageModel:
        files = sorted((job_dir / "debug").glob("agent-*.json"), key=lambda p: int(p.stem.split("-")[1]))
        return cls([json.loads(p.read_text(encoding="utf-8")) for p in files])

    def complete_json(self, *, model: str, system: str, prompt: str, schema: dict[str, Any]) -> dict[str, Any]:
        i = next((i for i, c in enumerate(self.calls) if c.get("system") == system), None)
        if i is None:
            raise ModelCallFailed("no saved answer for this model call")
        call = self.calls.pop(i)
        if "error" in call:
            unavailable = call.get("error_type") == "ModelUnavailable"
            raise (ModelUnavailable if unavailable else ModelCallFailed)(str(call["error"]))
        return dict(call["response"])
