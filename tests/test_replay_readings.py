"""Replay serves each vision call the reading saved for its (page, rendering tag), including a disagreeing one."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pytest

from adapters.models.replay import ReplayOCR, record_cassette
from domain.errors import ModelCallFailed


@dataclass
class _Img:
    number: int
    tag: str | None = None
    image_png: bytes = b""


def _job(tmp_path: Path, files: dict[str, str]) -> Path:
    job = tmp_path / "job"
    (job / "debug").mkdir(parents=True)
    for name, text in files.items():
        (job / "debug" / name).write_text(text, encoding="utf-8")
    return job


def _read(ocr: ReplayOCR, number: int, tag: str | None) -> str:
    return ocr.transcribe(_Img(number, tag), model="m").markdown  # type: ignore[arg-type]


@pytest.mark.req("REQ-05")
def test_tagged_readings_round_trip_through_cassette(tmp_path: Path) -> None:
    job = _job(
        tmp_path,
        {
            "page-001.md": "first",
            "retry-001.md": "second, disagrees",
            "band-0-001.md": "band zero",
            "band-1-001.md": "band one",
            "agent-01.json": "{}",
            "notes.md": "ignored",
        },
    )
    saved = record_cassette(job, tmp_path / "cassette")
    assert sorted(saved) == ["agent-01.json", "band-0-001.md", "band-1-001.md", "page-001.md", "retry-001.md"]
    ocr = ReplayOCR.from_job(tmp_path / "cassette")
    assert _read(ocr, 1, "page") == "first"
    assert _read(ocr, 1, "retry") == "second, disagrees"
    assert _read(ocr, 1, "band-0") == "band zero"
    assert _read(ocr, 1, "band-1") == "band one"


@pytest.mark.req("REQ-05")
def test_old_cassette_and_unknown_tag_fall_back_to_page_reading(tmp_path: Path) -> None:
    ocr = ReplayOCR.from_job(_job(tmp_path, {"page-002.md": "only"}))
    assert _read(ocr, 2, None) == "only"
    assert _read(ocr, 2, "retry") == "only"
    assert _read(ocr, 2, "native") == "only"


@pytest.mark.req("REQ-05")
def test_missing_page_raises(tmp_path: Path) -> None:
    ocr = ReplayOCR.from_job(_job(tmp_path, {"retry-003.md": "x"}))
    with pytest.raises(ModelCallFailed):
        _read(ocr, 3, "page")
