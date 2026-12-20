from __future__ import annotations

import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import httpx
import pytest
from devkit_evals.cases import Case

from adapters.sidecar.build import build_sidecar
from adapters.sidecar.routes import EvalSetup, load_digests, load_routes
from adapters.sidecar.serve import start_sidecar
from adapters.sidecar.settings import SidecarSettings
from evaltask.routed import eval_model
from evaltask.task import ROOT, parse_case

pytestmark = pytest.mark.req("REQ-22")

ROUTED = "openrouter/gemma-3-27b"
PHOTO = "tests/corpus/photo_800px.jpg"
PAGE = ROOT / "tests" / "cassettes" / "photo_800px.jpg" / "debug" / "page-001.md"


class FakeRouter:
    def __init__(self) -> None:
        self.calls = 0

    def __call__(self, sent: httpx.Request) -> httpx.Response:
        self.calls += 1
        text = PAGE.read_text(encoding="utf-8")
        usage = {"prompt_tokens": 100, "completion_tokens": 50}
        return httpx.Response(200, json={"choices": [{"message": {"content": text}}], "usage": usage})


def _in_test_sidecar(router: FakeRouter):
    @contextmanager
    def start(folder: Path) -> Iterator[Path]:
        setup = EvalSetup(routes=load_routes(), digests=load_digests(), transport=httpx.MockTransport(router))
        cfg = SidecarSettings(profile="eval", out_dir=folder / "sidecar", verify_model_server=False)
        sidecar = build_sidecar(cfg, {"ROUTER_API_KEY": "test-key"}, setup=setup)
        with tempfile.TemporaryDirectory(prefix="sc") as short:
            server = start_sidecar(Path(short) / "s.sock", sidecar.handlers, time_limit_s=30.0)
            try:
                yield server.path
            finally:
                server.close()
                for close in sidecar.closers:
                    close()

    return start


def _photo() -> Case:
    return Case(id="photo", tags=("image", "model"), split="dev", expected={}, input={"file": PHOTO})


def test_an_eval_model_name_maps_to_its_route_model_id() -> None:
    assert eval_model(ROUTED) == "google/gemma-3-27b-it"
    assert eval_model("local/qwen") is None
    assert eval_model("qwen3.5:latest") is None


def test_an_eval_model_runs_a_corpus_photo_through_the_eval_sidecar() -> None:
    router = FakeRouter()
    result = parse_case(_photo(), ROUTED, sidecar=_in_test_sidecar(router))
    out = result.output
    assert isinstance(out, dict)
    assert out["status"] in {"ok", "needs_review"}
    assert out["rows"]
    assert out["calls"] == router.calls >= 1
    assert [call.model for call in result.calls] == [ROUTED]


def test_a_missing_key_stops_the_eval_run_with_model_key_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ROUTER_API_KEY", raising=False)
    monkeypatch.delenv("ROUTER_BASE_URL", raising=False)
    out = parse_case(_photo(), ROUTED).output
    assert isinstance(out, dict)
    assert out["status"] == "failed"
    assert out["error_code"] == "model_key_missing"
