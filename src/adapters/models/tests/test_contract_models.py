from __future__ import annotations

import pytest

from adapters.models.local import LocalVisionOCR
from adapters.models.replay import ReplayLanguageModel
from application.ports import LanguageModel, PageImage, VisionOCR
from application.ports.fakes import FakeLanguageModel, FakeVisionOCR
from tests.fakes import EXPECTED_MD, FakeProvider

pytestmark = pytest.mark.req("REQ-28")

CONTRACTS = ("VisionOCR", "LanguageModel")


@pytest.fixture(params=["fake", "real"])
def ocr(request: pytest.FixtureRequest) -> VisionOCR:
    return FakeVisionOCR(EXPECTED_MD) if request.param == "fake" else LocalVisionOCR(FakeProvider())  # type: ignore[arg-type]


@pytest.fixture(params=["fake", "real"])
def llm(request: pytest.FixtureRequest) -> LanguageModel:
    answer = {"columns": []}
    if request.param == "fake":
        return FakeLanguageModel([answer])
    return ReplayLanguageModel([{"system": "map", "response": answer}])


def test_a_page_gives_its_markdown(ocr: VisionOCR) -> None:
    result = ocr.transcribe(PageImage(number=1, image_png=b"png"), model="m")
    assert result.markdown.strip() == EXPECTED_MD.strip()


def test_a_call_gives_its_json_answer(llm: LanguageModel) -> None:
    assert llm.complete_json(model="m", system="map", prompt="p", schema={}) == {"columns": []}
