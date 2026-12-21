from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pytest

from adapters.models import prompts
from adapters.models.prompts import prompt_set_hash
from adapters.models.replay import ReplayOCR, StaleCassette, record_cassette, require_current
from domain.kernel.errors import ModelCallFailed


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


PROVENANCE = {"model": "m", "model_digest": "sha256:abc", "prompt_set": "1111222233334444", "recorded": "2026-12-21"}


@pytest.mark.req("REQ-05")
def test_a_recorded_cassette_names_its_model_and_prompt_set(tmp_path: Path) -> None:
    record_cassette(_job(tmp_path, {"page-001.md": "x"}), tmp_path / "c", provenance=PROVENANCE)
    assert require_current(tmp_path / "c", "1111222233334444") == PROVENANCE


@pytest.mark.req("REQ-05")
def test_replay_refuses_a_cassette_from_other_prompts(tmp_path: Path) -> None:
    record_cassette(_job(tmp_path, {"page-001.md": "x"}), tmp_path / "c", provenance=PROVENANCE)
    with pytest.raises(StaleCassette, match=r"1111222233334444.*5555666677778888.*make test golden"):
        require_current(tmp_path / "c", "5555666677778888")


@pytest.mark.req("REQ-05")
def test_replay_refuses_a_cassette_without_provenance(tmp_path: Path) -> None:
    record_cassette(_job(tmp_path, {"page-001.md": "x"}), tmp_path / "c")
    with pytest.raises(StaleCassette, match="make test golden"):
        require_current(tmp_path / "c", "1111222233334444")


@pytest.mark.req("REQ-05")
def test_the_prompt_set_changes_with_the_scan_prompt(monkeypatch: pytest.MonkeyPatch) -> None:
    before = prompt_set_hash()
    monkeypatch.setattr(prompts, "VISION_SCAN_SYSTEM", prompts.VISION_SCAN_SYSTEM + " ")
    assert prompt_set_hash() != before


@pytest.mark.req("REQ-05")
def test_every_saved_cassette_matches_the_current_prompts() -> None:
    root = Path(__file__).parent / "cassettes"
    for cassette in sorted(p for p in root.iterdir() if p.is_dir()):
        assert require_current(cassette, prompt_set_hash())["model_digest"]
