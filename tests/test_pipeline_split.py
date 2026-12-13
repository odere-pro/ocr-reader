from __future__ import annotations

import importlib
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[1] / "src" / "application"
MODULES = ("pipeline", "stage_extract", "stage_transform", "stage_export")
MAX_LINES = 350


@pytest.mark.req("REQ-28")
@pytest.mark.parametrize("name", MODULES)
def test_stage_module_exists_and_is_small(name: str) -> None:
    found = sorted(APP.rglob(f"{name}.py"))
    assert len(found) == 1, f"{name}.py is missing or not unique"
    path = found[0]
    lines = len(path.read_text(encoding="utf-8").splitlines())
    assert lines <= MAX_LINES, f"{name}.py has {lines} lines (max {MAX_LINES})"
    importlib.import_module(".".join(path.relative_to(APP.parent).with_suffix("").parts))


@pytest.mark.req("REQ-28")
def test_each_stage_owns_its_methods() -> None:
    from application.pipeline import pipeline
    from application.pipeline.extract import stage_extract
    from application.pipeline.output import stage_export
    from application.pipeline.transform import stage_transform

    owners = {
        pipeline: ("parse", "_load", "_stage", "_check", "_progress", "_fail", "_quality"),
        stage_export: ("_export", "_write_outputs", "_record"),
        stage_extract: ("_read", "_extract", "_ocr_page", "_ocr_once", "_reread"),
        stage_transform: (
            "_transform",
            "_kind",
            "_primary",
            "_gate",
            "_source_lines",
            "_resolve",
            "_may_draft",
            "_draft",
            "_reread_failing_pages",
            "_learn",
            "_detect_bank",
        ),
    }
    svc = pipeline.ParseStatementService
    for module, methods in owners.items():
        for m in methods:
            assert getattr(svc, m).__module__ == module.__name__, f"{m} should live in {module.__name__}"
