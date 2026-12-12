from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parent.parent / "src"
MAX_LINES = 350
FILES = sorted(SRC.rglob("*.py"))


@pytest.mark.req("REQ-28")
def test_source_files_found() -> None:
    assert FILES


@pytest.mark.req("REQ-28")
@pytest.mark.parametrize("path", FILES, ids=lambda p: str(p.relative_to(SRC)))
def test_module_within_line_limit(path: Path) -> None:
    lines = len(path.read_text(encoding="utf-8").splitlines())
    assert lines <= MAX_LINES, f"{path.relative_to(SRC)} has {lines} lines (max {MAX_LINES})"
