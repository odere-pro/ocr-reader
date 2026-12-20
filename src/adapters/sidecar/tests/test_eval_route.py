from __future__ import annotations

import base64
import hashlib
import json
import logging
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from typing import Any

import httpx
import pytest

from adapters.models import local
from adapters.models.router import RouterProvider
from adapters.sidecar.build import RouteKeyMissing, Sidecar, build_sidecar
from adapters.sidecar.handlers import model_door
from adapters.sidecar.routes import ROOT, EvalSetup, load_digests, load_routes
from adapters.sidecar.run import EXIT_CONFIGURATION, main
from adapters.sidecar.serve import start_sidecar
from adapters.sidecar.settings import SidecarSettings
from adapters.sidecar.tests.running import exchange
from adapters.sidecar.wire import (
    CODE_KEY,
    HELLO,
    INPUT_BYTES_KEY,
    INPUT_SHA256_KEY,
    LANGUAGE_MODEL,
    OK_KEY,
    VISION_OCR,
    body_of,
    request,
)
from adapters.sidecar_client import SidecarLink, SidecarVisionOCR
from application.ports import PageImage
from domain.kernel.errors import ConfigurationError, OcrReaderError
from ops.gateway import Completion, GatewayError, Usage

pytestmark = pytest.mark.req("REQ-22")

KEY = "sk-or-test-not-a-real-key-7f3a"
KEYS = {"ROUTER_API_KEY": KEY}
MODEL = "google/gemma-3-27b-it"
CORPUS_FILE = ROOT / "tests" / "corpus" / "photo_800px.jpg"
LISTED = hashlib.sha256(CORPUS_FILE.read_bytes()).hexdigest()
REAL = hashlib.sha256(b"a real statement of a real person").hexdigest()
TABLE = "| Date | Description | Amount |\n|---|---|---|\n| 2026-01-02 | Coffee | -3.50 |\n"


class FakeRouter:
    def __init__(self, status: int = 200) -> None:
        self.status = status
        self.requests: list[httpx.Request] = []

    def __call__(self, sent: httpx.Request) -> httpx.Response:
        self.requests.append(sent)
        if self.status != 200:
            return httpx.Response(self.status, text=f"bad key {sent.headers.get('Authorization')}")
        answer = {"choices": [{"message": {"content": TABLE}}], "usage": {"prompt_tokens": 9, "completion_tokens": 4}}
        return httpx.Response(200, json=answer)


def _setup(router: FakeRouter) -> EvalSetup:
    return EvalSetup(routes=load_routes(), digests=load_digests(), transport=httpx.MockTransport(router))


def _settings(tmp_path: Path, profile: str = "eval") -> SidecarSettings:
    return SidecarSettings(profile=profile, out_dir=tmp_path, verify_model_server=False)  # type: ignore[arg-type]


@contextmanager
def _sidecar(tmp_path: Path, router: FakeRouter, *, profile: str = "eval") -> Iterator[Path]:
    sidecar: Sidecar = build_sidecar(_settings(tmp_path, profile), KEYS, setup=_setup(router))
    with tempfile.TemporaryDirectory(prefix="sc") as folder:
        server = start_sidecar(Path(folder) / "s.sock", sidecar.handlers, time_limit_s=5.0)
        try:
            yield server.path
        finally:
            server.close()
            for close in sidecar.closers:
                close()


def _page(path: Path, digest: str, payload: bytes = CORPUS_FILE.read_bytes()) -> list[Any]:
    page = {"number": 1, "text_layer": "", "capture": "photo", "tag": "page"}
    body = {"model": MODEL, "page": page, INPUT_SHA256_KEY: digest}
    return exchange(path, request(HELLO), request(VISION_OCR, body, payload))


def _code(frames: list[Any]) -> Any:
    last = frames[-1].header
    return "ok" if last.get(OK_KEY) is True else last.get(CODE_KEY)


def test_a_listed_corpus_file_passes_the_eval_route_with_one_call(tmp_path: Path) -> None:
    router = FakeRouter()
    with _sidecar(tmp_path, router) as path:
        frames = _page(path, LISTED)
    assert _code(frames) == "ok"
    assert body_of(frames[-1])["result"]["markdown"].startswith("| Date")
    assert len(router.requests) == 1
    sent = json.loads(router.requests[0].content)
    assert sent["provider"] == {"data_collection": "deny", "zdr": True}
    assert router.requests[0].url.scheme == "https"
    assert router.requests[0].headers["Authorization"] == f"Bearer {KEY}"


def test_a_file_off_the_allow_list_is_refused_with_no_outbound_call(tmp_path: Path) -> None:
    router = FakeRouter()
    with _sidecar(tmp_path, router) as path:
        assert _code(_page(path, REAL, b"a real statement of a real person")) == "model_route_refused"
        assert _code(_page(path, "", b"other bytes")) == "model_route_refused"
    assert router.requests == []


def test_a_listed_digest_with_other_bytes_is_refused_with_no_call(tmp_path: Path) -> None:
    router = FakeRouter()
    with _sidecar(tmp_path, router) as path:
        assert _code(_page(path, LISTED, b"a real statement of a real person")) == "model_route_refused"
    assert router.requests == []


def test_the_sidecar_hashes_the_bytes_and_not_the_callers_digest(tmp_path: Path) -> None:
    router = FakeRouter()
    with _sidecar(tmp_path, router) as path:
        assert _code(_page(path, REAL)) == "ok"
    assert len(router.requests) == 1


def _text(path: Path, input_file: bytes = b"") -> list[Any]:
    body = {"model": MODEL, "system": "s", "prompt": "p", "schema": {}, INPUT_SHA256_KEY: LISTED}
    body[INPUT_BYTES_KEY] = len(input_file)
    return exchange(path, request(HELLO), request(LANGUAGE_MODEL, body, input_file))


def test_a_text_call_without_file_bytes_never_opens_the_eval_route(tmp_path: Path) -> None:
    router = FakeRouter()
    with _sidecar(tmp_path, router) as path:
        assert _code(_text(path)) == "model_route_refused"
        assert _code(_text(path, b"a real statement of a real person")) == "model_route_refused"
    assert router.requests == []


def test_a_call_that_leads_with_the_listed_file_bytes_opens_the_eval_route(tmp_path: Path) -> None:
    router = FakeRouter()
    page = {"number": 1, "text_layer": "", "capture": "photo", "tag": "page"}
    vision = {"model": MODEL, "page": page, INPUT_BYTES_KEY: len(CORPUS_FILE.read_bytes())}
    with _sidecar(tmp_path, router) as path:
        assert _code(_text(path, CORPUS_FILE.read_bytes())) == "model_error"
        found = exchange(path, request(HELLO), request(VISION_OCR, vision, CORPUS_FILE.read_bytes() + b"png"))
    assert _code(found) == "ok"
    assert len(router.requests) == 2
    assert base64.b64encode(b"png").decode() in router.requests[1].content.decode()


@pytest.mark.parametrize("size", [-1, 10**9, "12"])
def test_an_input_size_off_the_payload_is_an_invalid_request(tmp_path: Path, size: Any) -> None:
    router = FakeRouter()
    page = {"number": 1, "text_layer": "", "capture": "photo", "tag": "page"}
    with _sidecar(tmp_path, router) as path:
        found = exchange(
            path, request(HELLO), request(VISION_OCR, {"model": MODEL, "page": page, INPUT_BYTES_KEY: size})
        )
    assert _code(found) == "invalid_request"
    assert router.requests == []


def test_the_app_profile_refuses_the_eval_route(tmp_path: Path) -> None:
    router = FakeRouter()
    with _sidecar(tmp_path, router, profile="app") as path:
        assert _code(_page(path, LISTED)) == "model_route_refused"
    assert router.requests == []


@pytest.mark.parametrize("keys", [{}, {"ROUTER_API_KEY": ""}, {"ROUTER_API_KEY": "  "}])
def test_the_eval_profile_stops_at_start_without_a_key(tmp_path: Path, keys: dict[str, str]) -> None:
    router = FakeRouter()
    with pytest.raises(RouteKeyMissing) as caught:
        build_sidecar(_settings(tmp_path), keys, setup=_setup(router))
    assert caught.value.routes == tuple(route.name for route in load_routes())
    assert router.requests == []


@pytest.mark.parametrize("keys", [{}, {"ROUTER_API_KEY": ""}, {"ROUTER_API_KEY": "  "}])
def test_a_missing_key_gives_model_key_missing_with_no_call(keys: dict[str, str]) -> None:
    calls: list[str] = []
    door = model_door("http://127.0.0.1:11434", time_limit_s=5.0, keys=keys, profile="eval", setup=_setup(FakeRouter()))
    with pytest.raises(GatewayError) as caught:
        door.run(MODEL, lambda: Completion(calls.append("sent") or ""), input_sha256=LISTED)
    assert caught.value.code == "model_key_missing"
    assert calls == []


def test_the_app_profile_starts_without_a_key(tmp_path: Path) -> None:
    sidecar = build_sidecar(_settings(tmp_path, "app"), {}, setup=_setup(FakeRouter()))
    for close in sidecar.closers:
        close()
    assert sidecar.handlers.routed == {}


def test_the_entry_point_exits_78_and_names_the_route_without_its_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    config = tmp_path / "ocr-reader.toml"
    config.write_text(f'profile = "eval"\nverify_model_server = false\nout_dir = "{tmp_path}"\n', encoding="utf-8")
    monkeypatch.setenv("OCR_READER_CONFIG", str(config))
    monkeypatch.setenv("OCR_SIDECAR_SOCKET", str(tmp_path / "s.sock"))
    monkeypatch.setenv("ROUTER_API_KEY", "")
    assert main([]) == EXIT_CONFIGURATION
    said = capsys.readouterr().err
    assert all(route.name in said for route in load_routes())
    assert not (tmp_path / "s.sock").exists()


def test_the_key_never_shows_in_a_frame_a_log_an_error_or_a_repr(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    router = FakeRouter(status=401)
    with _sidecar(tmp_path, router) as path:
        frames = _page(path, LISTED)
        client = SidecarVisionOCR(SidecarLink(path), input_file=CORPUS_FILE.read_bytes())
        with pytest.raises(OcrReaderError) as caught:
            client.transcribe(PageImage(number=1, image_png=b"png", capture="photo"), model=MODEL)
    assert len(router.requests) == 2
    route = load_routes()[0]
    provider = RouterProvider(route.base_url, key=KEY, provider=route.provider, timeout=1.0, max_tokens=1)
    shown = [caplog.text, repr(frames), str(caught.value), repr(caught.value), repr(client), repr(provider)]
    provider.close()
    shown += [path.read_bytes().decode("latin-1") for path in tmp_path.rglob("*") if path.is_file()]
    assert all(KEY not in text for text in shown)


def _answered(sidecar: Sidecar, digest: str = LISTED) -> str:
    page = {"number": 1, "text_layer": "", "capture": "photo", "tag": "page"}
    body = {"model": MODEL, "page": page, INPUT_SHA256_KEY: digest}
    return _code([sidecar.handlers.answer(request(VISION_OCR, body, CORPUS_FILE.read_bytes()))])


def test_the_gateway_counts_the_tokens_of_a_routed_call(tmp_path: Path) -> None:
    sidecar = build_sidecar(_settings(tmp_path), KEYS, setup=_setup(FakeRouter()))
    assert _answered(sidecar) == "ok"
    assert sidecar.handlers.door.gateway.usage() == Usage(calls=1, in_tokens=9, out_tokens=4)


def test_a_sidecar_call_does_not_wait_on_the_in_process_gate(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(local, "_gate", local._ModelGate(1))
    cfg = replace(_settings(tmp_path), model_timeout_s=1.0)
    sidecar = build_sidecar(cfg, KEYS, setup=_setup(FakeRouter()))
    with local._gate:
        assert _answered(sidecar) == "ok"


def test_a_route_base_url_override_keeps_the_host_list_of_the_models_file() -> None:
    route = load_routes(base_url="https://elsewhere.example/api/v1")[0]
    assert route.base_url == "https://elsewhere.example/api/v1"
    assert route.host == "openrouter.ai"
    assert MODEL in route.models


def test_the_digest_list_holds_the_corpus_and_the_synthetic_files() -> None:
    digests = load_digests()
    manifest = json.loads((ROOT / "tests" / "corpus" / "MANIFEST.json").read_text(encoding="utf-8"))
    assert {entry["sha256"] for entry in manifest["files"].values()} <= digests
    assert REAL not in digests


def test_missing_route_files_give_an_empty_setup(tmp_path: Path) -> None:
    assert load_routes(tmp_path / "none.yaml") == ()
    assert load_digests((tmp_path / "none.json",)) == frozenset()


def test_a_profile_off_the_list_is_a_configuration_error(tmp_path: Path) -> None:
    with pytest.raises(ConfigurationError):
        _settings(tmp_path, "public")
