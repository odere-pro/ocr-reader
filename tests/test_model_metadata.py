"""``prompt_hash``, ``pages_vlm`` and ``execution_path`` in the report metadata."""

from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace

import pytest

from adapters.models import prompts
from adapters.models.local import LocalVisionOCR
from application import agents
from application.ports import OCRResult, PageImage, RepairContext
from domain.report import ModelsInfo, PageExtraction, execution_summary

from .test_use_case import GOOD_MD, FakeLLM, FakeOCR, _png, req, scan_pdf, service, statement_pdf


class _Provider:
    def vision(self, *, model, prompt, image_png, system=None):
        return SimpleNamespace(text="| a |", truncated=False, prompt_tokens=1, completion_tokens=2)


def _page(**kw) -> PageImage:
    return PageImage(number=1, image_png=b"x", **kw)


def _hash(**kw) -> str | None:
    ocr = LocalVisionOCR(_Provider())  # pyright: ignore[reportArgumentType]  # partial fake provider
    return ocr.transcribe(_page(**kw.pop("page", {})), model="qwen3.5:latest", **kw).prompt_hash


def _ext(method: str) -> PageExtraction:
    return PageExtraction(page=1, method=method)  # pyright: ignore[reportArgumentType]  # tests pass odd methods


# ------------------------------------------------------------------ the adapter


@pytest.mark.req("REQ-24")
def test_adapter_returns_a_stable_16_hex_hash():
    h = _hash()
    assert h is not None
    assert len(h) == 16
    assert int(h, 16) >= 0
    assert _hash() == h


@pytest.mark.req("REQ-24")
def test_hash_follows_the_templates_actually_used():
    scan = _hash()
    photo = _hash(page={"capture": "photo"})
    digital = _hash(page={"text_layer": "x" * 500})
    repair = _hash(repair_context=RepairContext(page=1))
    assert len({scan, photo, digital, repair}) == 4


@pytest.mark.req("REQ-24")
def test_hash_ignores_page_data_in_the_filled_template():
    a = _hash(page={"text_layer": "A" * 500})
    b = _hash(page={"text_layer": "B" * 500})
    assert a == b
    assert _hash(repair_context=RepairContext(page=1, break_details=("x",))) == _hash(
        repair_context=RepairContext(page=7)
    )


@pytest.mark.req("REQ-24")
def test_hash_includes_the_text_agent_templates(monkeypatch):
    before = _hash()
    monkeypatch.setattr(agents, "MAPPING_SYSTEM", agents.MAPPING_SYSTEM + " changed")
    monkeypatch.setattr(agents, "RECIPE_SYSTEM", agents.RECIPE_SYSTEM + " changed")
    assert _hash() != before


@pytest.mark.req("REQ-24")
def test_hash_follows_the_vision_templates(monkeypatch):
    base = prompts.PROFILES["default"]
    edited = replace(base, plain=base.plain + " changed")
    assert edited.prompt_hash(None) != base.prompt_hash(None)
    monkeypatch.setitem(prompts.PROFILES, "default", edited)
    assert _hash() != base.prompt_hash(None)


@pytest.mark.req("REQ-24")
def test_the_model_request_is_unchanged():
    system, user = prompts.PROFILES["default"].messages(None)
    assert system == prompts.VISION_SCAN_SYSTEM
    assert user == prompts.VISION_SCAN_USER


# ------------------------------------------------------------------ execution_summary


@pytest.mark.req("REQ-24")
@pytest.mark.parametrize(
    ("methods", "path", "vlm"),
    [
        ([], None, 0),
        (["text", "sheet"], "deterministic", 0),
        (["ocr", "ocr+text_layer"], "vlm", 2),
        (["text", "ocr"], "mixed", 1),
        (["sheet", "ocr+text_layer"], "mixed", 1),
    ],
)
def test_execution_summary(methods, path, vlm):
    assert execution_summary([_ext(m) for m in methods]) == (path, vlm)


@pytest.mark.req("REQ-24")
def test_old_reports_still_load():
    m = ModelsInfo.model_validate({"model": "m", "used": [], "calls": 0})
    assert (m.prompt_hash, m.pages_vlm, m.execution_path) == (None, 0, None)


# ------------------------------------------------------------------ the pipeline


@pytest.mark.req("REQ-24")
def test_digital_pdf_is_deterministic():
    svc, _, _ = service(FakeOCR([GOOD_MD]), FakeLLM([]))
    m = svc.parse(req("s.pdf", statement_pdf())).metadata.models
    assert (m.execution_path, m.pages_vlm, m.prompt_hash) == ("deterministic", 0, None)


@pytest.mark.req("REQ-24")
def test_photo_is_vlm_and_carries_the_adapter_hash():
    class Hashed(FakeOCR):
        def transcribe(self, page: PageImage, *, model: str, repair_context=None) -> OCRResult:
            r = super().transcribe(page, model=model, repair_context=repair_context)
            return OCRResult(markdown=r.markdown, model=r.model, seconds=r.seconds, prompt_hash="abcd1234abcd1234")

    svc, _, _ = service(Hashed([GOOD_MD]), FakeLLM([]))
    m = svc.parse(req("p.png", _png())).metadata.models
    assert (m.execution_path, m.pages_vlm, m.prompt_hash) == ("vlm", 1, "abcd1234abcd1234")


@pytest.mark.req("REQ-24")
def test_scan_without_adapter_hash_leaves_it_empty():
    svc, _, _ = service(FakeOCR([GOOD_MD]), FakeLLM([]))
    m = svc.parse(req("scan.pdf", scan_pdf())).metadata.models
    assert (m.execution_path, m.pages_vlm, m.prompt_hash) == ("vlm", 1, None)


@pytest.mark.req("REQ-24")
def test_distinct_page_hashes_combine_order_independently():
    a, b = ModelsInfo(), ModelsInfo()
    for x in ("1111111111111111", "2222222222222222", "1111111111111111"):
        a.add_prompt_hash(x)
    for x in ("2222222222222222", "1111111111111111"):
        b.add_prompt_hash(x)
    assert a.prompt_hash == b.prompt_hash not in (None, "1111111111111111", "2222222222222222")
    single = ModelsInfo()
    single.add_prompt_hash("1111111111111111")
    single.add_prompt_hash(None)
    assert single.prompt_hash == "1111111111111111"


@pytest.mark.req("REQ-24")
def test_hash_selection_matches_the_request_selection():
    """prompt_hash hashes the system template that ``messages`` sends, for every route."""
    prof, text = prompts.PROFILES["default"], prompts.text_agent_templates()
    routes = [
        ({}, prompts.VISION_SCAN_SYSTEM, prof.plain),
        ({"capture": "photo"}, prompts.VISION_PHOTO_SYSTEM, prompts.VISION_PHOTO_USER),
        ({"repair": RepairContext(page=1)}, prompts.VISION_BALANCE_REPAIR_SYSTEM, prompts.VISION_BALANCE_REPAIR_USER),
    ]
    for kw, system, user in routes:
        assert prof.messages(None, **kw)[0] == system
        assert prof.prompt_hash(None, **kw) == prompts.hash_templates(system, user, *text)
    layer = "x" * 500
    assert prof.messages(layer)[0] == prompts.VISION_DIGITAL_HYBRID_SYSTEM
    assert prof.prompt_hash(layer) == prompts.hash_templates(
        prompts.VISION_DIGITAL_HYBRID_SYSTEM, prompts.VISION_DIGITAL_LAYOUT_USER, *text
    )
