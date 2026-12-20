from __future__ import annotations

from collections.abc import Iterator

import pytest

from adapters.models.local import LocalVisionOCR
from adapters.models.replay import ReplayLanguageModel
from adapters.sidecar.tests.running import fake_handlers, running_sidecar
from adapters.sidecar_client import SidecarLanguageModel, SidecarLink, SidecarVisionOCR
from application.ports import LanguageModel, PageImage, VisionOCR
from application.ports.fakes import FakeLanguageModel, FakeVisionOCR
from tests.fakes import EXPECTED_MD, FakeProvider

pytestmark = pytest.mark.req("REQ-28")

CONTRACTS = ("VisionOCR", "LanguageModel")


def _real_llm() -> LanguageModel:
    return ReplayLanguageModel([{"system": "map", "response": {"columns": []}}])


@pytest.fixture(params=["fake", "real", "sidecar"])
def ocr(request: pytest.FixtureRequest) -> Iterator[VisionOCR]:
    if request.param == "sidecar":
        with running_sidecar(fake_handlers(LocalVisionOCR(FakeProvider()))) as path:  # type: ignore[arg-type]
            yield SidecarVisionOCR(SidecarLink(path))
        return
    yield FakeVisionOCR(EXPECTED_MD) if request.param == "fake" else LocalVisionOCR(FakeProvider())  # type: ignore[arg-type]


@pytest.fixture(params=["fake", "real", "sidecar"])
def llm(request: pytest.FixtureRequest) -> Iterator[LanguageModel]:
    if request.param == "sidecar":
        with running_sidecar(fake_handlers(llm=_real_llm())) as path:
            yield SidecarLanguageModel(SidecarLink(path))
        return
    yield FakeLanguageModel([{"columns": []}]) if request.param == "fake" else _real_llm()


def test_a_page_gives_its_markdown(ocr: VisionOCR) -> None:
    result = ocr.transcribe(PageImage(number=1, image_png=b"png"), model="m")
    assert result.markdown.strip() == EXPECTED_MD.strip()


def test_a_call_gives_its_json_answer(llm: LanguageModel) -> None:
    assert llm.complete_json(model="m", system="map", prompt="p", schema={}) == {"columns": []}
