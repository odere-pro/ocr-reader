"""Model adapters that replay a job's saved model I/O instead of calling a model.

Used by ``ocr-reader rebuild``: ``ReplayOCR`` serves (possibly hand-edited) ``debug/page-NNN.md``;
``ReplayLanguageModel`` serves the saved bank-identification and recipe-drafting answers in ``debug/agent-NN.json``,
so a failed run is reproduced offline.

The debug file names look like ``debug/<rendering tag>-NNN.md``.
"""

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path
from typing import Any

from application.ports import OCRResult, PageImage, RepairContext
from domain.errors import ModelCallFailed, ModelUnavailable

_READING = re.compile(r"^(page|retry|native|band-\d+)-(\d+)\.md$")


def record_cassette(job_dir: Path, dest: Path) -> list[str]:
    """Record mode: copy a finished job's saved model I/O (``debug/page-*.md``, ``debug/agent-*.json``) to ``dest``
    so ``ReplayOCR.from_job`` / ``ReplayLanguageModel.from_job`` can serve it offline. Returns the copied names."""
    (dest / "debug").mkdir(parents=True, exist_ok=True)
    saved = []
    for src in sorted((job_dir / "debug").glob("*")):
        if src.name.startswith(("page-", "agent-")) or _READING.match(src.name):
            shutil.copy2(src, dest / "debug" / src.name)
            saved.append(src.name)
    return saved


class ReplayOCR:
    """Serves each vision call the reading saved for its (page, rendering tag); an old cassette without tagged
    files, or a tag it never saved, falls back to ``page-NNN.md``."""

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
        """Saved Markdown is replayed as is; a repair context changes nothing."""
        tag = getattr(page, "tag", None)
        text = self.tagged.get((page.number, tag)) if tag else None
        if text is None:
            text = self.pages.get(page.number)
        if text is None:
            raise ModelCallFailed(f"no saved markdown for page {page.number}")
        return OCRResult(markdown=text, model="replay", seconds=0.0)


class ReplayLanguageModel:
    """``LanguageModel`` that answers each call with the next saved call for the same system prompt (bank
    identification and recipe drafting each keep their order). A saved error is raised again."""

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
