from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import httpx
import pytest

from adapters.models import check
from adapters.models.digest import DigestGuard, load_digests
from adapters.models.http import VisionResult
from adapters.models.local import LocalLanguageModel, LocalVisionOCR
from adapters.models.ollama import OllamaProvider
from application.ports import PageImage
from domain.kernel.errors import Code, OcrReaderError
from wiring import ReaderConfig, _models

MODEL = "qwen3.5:latest"
EVALUATED = "d63f830f" + "0" * 56
PAGE = PageImage(number=1, image_png=b"x")


class FakeModel:
    def __init__(self, installed: str | None = EVALUATED, down: bool = False) -> None:
        self.installed, self.down = installed, down
        self.calls = 0
        self.last_usage = (0, 0)

    def tags(self) -> dict[str, Any]:
        if self.down:
            from adapters.models.http import ProviderError

            raise ProviderError("ollama at http://127.0.0.1:11434 unreachable: refused")
        return {"models": [{"name": MODEL, "digest": self.installed}]}

    def vision(self, **_: Any) -> VisionResult:
        self.calls += 1
        return VisionResult(text="| a |")

    def complete_json(self, **_: Any) -> dict[str, Any]:
        self.calls += 1
        return {"a": 1}


def _read(model: Any, record: dict[str, str | None]) -> Any:
    return LocalVisionOCR(model, digest=DigestGuard(model.tags, record)).transcribe(PAGE, model=MODEL)


def _ask(model: FakeModel, record: dict[str, str | None]) -> Any:
    llm = LocalLanguageModel(model, digest=DigestGuard(model.tags, record))
    return llm.complete_json(model=MODEL, system="s", prompt="p", schema={})


CALLS = pytest.mark.parametrize("call", [_read, _ask], ids=["vision", "text"])


@pytest.mark.req("REQ-23")
@CALLS
def test_a_model_with_its_evaluated_digest_runs(call: Any):
    model = FakeModel()
    call(model, {MODEL: EVALUATED})
    assert model.calls == 1


@pytest.mark.req("REQ-23")
@CALLS
@pytest.mark.parametrize("record", [{MODEL: "a" * 64}, {MODEL: None}, {}], ids=["changed", "null", "absent"])
def test_a_model_without_an_eval_record_for_its_build_is_not_called(call: Any, record: dict[str, str | None]):
    model = FakeModel()
    with pytest.raises(OcrReaderError) as caught:
        call(model, record)
    assert caught.value.code == Code.MODEL_NOT_EVALUATED
    assert model.calls == 0


@pytest.mark.req("REQ-23")
def test_a_server_that_is_down_keeps_the_model_unavailable_code():
    model = FakeModel(down=True)
    with pytest.raises(OcrReaderError) as caught:
        _read(model, {MODEL: EVALUATED})
    assert caught.value.code == Code.MODEL_UNAVAILABLE
    assert model.calls == 0


@pytest.mark.req("REQ-23")
def test_the_record_holds_the_full_digest_of_the_evaluated_local_model():
    digest = load_digests()[MODEL]
    assert digest is not None
    assert digest.startswith("d63f830f")
    assert len(digest) == 64


@pytest.mark.req("REQ-23")
def test_a_missing_record_file_evaluates_no_model(tmp_path: Any):
    assert load_digests(tmp_path / "none.yaml") == {}


@pytest.mark.req("REQ-23")
def test_wiring_gives_the_config_record_to_the_ollama_clients(tmp_path: Any):
    cfg = ReaderConfig(model_digests={MODEL: EVALUATED}, verify_model_server=False)
    models = _models(cfg, None, None)
    assert models.ocr.digest.record == {MODEL: EVALUATED}
    assert models.llm.digest is models.ocr.digest
    for close in models.closers:
        close()


@pytest.mark.req("REQ-23")
def test_wiring_skips_the_check_for_an_injected_model():
    fake = object()
    models = _models(ReaderConfig(), fake, fake)
    assert models.ocr is fake


def _tags(digest: str) -> httpx.MockTransport:
    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": MODEL, "digest": digest}]})
        return httpx.Response(200, json={})

    return httpx.MockTransport(answer)


@pytest.mark.req("REQ-23")
@pytest.mark.parametrize(("installed", "ok"), [(EVALUATED, True), ("b" * 64, False)])
def test_doctor_checks_the_digest(monkeypatch: pytest.MonkeyPatch, installed: str, ok: bool):
    client = OllamaProvider(
        "http://127.0.0.1:11434", timeout=1, temperature=0, num_ctx=8, max_tokens=9, keep_alive="1m", think=False,
        transport=_tags(installed),
    )  # fmt: skip
    monkeypatch.setattr(check, "make_client", lambda *_, **__: client)
    cfg = SimpleNamespace(
        base_url=None, provider="ollama", verify_model_server=False, model=MODEL,
        allowed_model_hosts=("127.0.0.1",), allowed_model_servers=[], model_digests={MODEL: EVALUATED},
    )  # fmt: skip
    result, text = check.check_model(cfg)
    assert result is ok
    assert ("eval record" in text) is not ok


@pytest.mark.req("REQ-23")
@CALLS
def test_a_refused_build_counts_as_no_model_call(call: Any):
    from application.model_calls import NOT_ASKED, ModelCall, timed
    from application.ports.fakes import FixedClock

    calls: list[ModelCall] = []
    with pytest.raises(OcrReaderError), timed("vision", MODEL, calls.append, clock=FixedClock()):
        call(FakeModel(), {})
    assert calls[0].outcome in NOT_ASKED
