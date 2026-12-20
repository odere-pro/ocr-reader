from __future__ import annotations

import json
import threading
import time

import httpx
import pytest

from adapters.models import OllamaProvider, OpenAICompatProvider, http, local
from adapters.models.http import HttpProvider, ProviderError
from application.ports import PageImage
from domain.kernel.errors import ConfigurationError
from security import NetworkBlockedError
from wiring import ReaderConfig

URL = "http://127.0.0.1:11434"


def ollama(handler, **kw):
    return OllamaProvider(URL, timeout=120, temperature=0, num_ctx=8192, max_tokens=4096, keep_alive="5m",
                          think=None, transport=httpx.MockTransport(handler), **kw)  # fmt: skip


@pytest.mark.req("REQ-23")
@pytest.mark.parametrize("status", [502, 503, 504])
def test_a_busy_server_answer_gets_one_call_and_its_status(status):
    calls = []

    def handler(req):
        calls.append(1)
        return httpx.Response(status) if len(calls) < 2 else httpx.Response(200, json={"models": []})

    with pytest.raises(ProviderError, match=str(status)):
        ollama(handler).list_models()
    assert len(calls) == 1


@pytest.mark.req("REQ-23")
def test_a_refused_connection_gets_one_call_and_unreachable():
    calls = []

    def handler(req):
        calls.append(1)
        raise httpx.ConnectError("refused")

    with pytest.raises(ProviderError, match="unreachable"):
        ollama(handler).list_models()
    assert len(calls) == 1


@pytest.mark.req("REQ-23")
@pytest.mark.parametrize("call", ["vision", "complete_json"])
def test_a_model_that_rejects_think_fails_with_one_chat_call(call):
    chats = []

    def handler(req):
        if req.url.path == "/api/show":
            return httpx.Response(200, json={})
        chats.append(json.loads(req.content))
        return httpx.Response(400, text="model does not support thinking")

    provider = ollama(handler)
    provider.think = True
    calls = {
        "vision": lambda: provider.vision(model="m", prompt="p", image_png=b"png"),
        "complete_json": lambda: provider.complete_json(model="m", system="s", prompt="p", schema={}),
    }
    with pytest.raises(ProviderError, match="thinking"):
        calls[call]()
    assert [chat["think"] for chat in chats] == [True]


@pytest.mark.req("REQ-23")
def test_no_retry_on_500_or_read_timeout():
    calls = []

    def h500(req):
        calls.append(1)
        return httpx.Response(500, text="boom")

    with pytest.raises(ProviderError, match="500"):
        ollama(h500).list_models()
    assert len(calls) == 1

    def timeout(req):
        calls.append(1)
        raise httpx.ReadTimeout("slow")

    calls.clear()
    with pytest.raises(ProviderError):
        ollama(timeout).list_models()
    assert len(calls) == 1


@pytest.mark.req("REQ-23")
def test_timeout_and_redirect_settings():
    client = ollama(lambda r: httpx.Response(200, json={}))._client
    assert client.timeout.connect == 5
    assert client.timeout.read == 120
    assert client.follow_redirects is False


@pytest.mark.req("REQ-23")
def test_redirect_not_followed():
    def handler(req):
        return httpx.Response(302, headers={"location": "http://203.0.113.9/x"})

    with pytest.raises(ProviderError, match="non-JSON"):
        ollama(handler).list_models()


@pytest.mark.req("REQ-23")
def test_allowed_hosts():
    with pytest.raises(NetworkBlockedError):
        HttpProvider("http://192.168.1.5:11434", 10)
    with pytest.raises(NetworkBlockedError):
        HttpProvider("http://127.0.0.2:11434", 10)
    HttpProvider("http://[::1]:11434", 10)


@pytest.mark.req("REQ-23")
@pytest.mark.parametrize("host", ["host.docker.internal", "192.168.1.5", "models.example.com", "192.0.2.1"])
def test_a_listed_host_that_is_not_loopback_is_refused(host):
    with pytest.raises(NetworkBlockedError, match="only localhost"):
        HttpProvider(f"http://{host}:11434", 10, allowed_hosts=(host,))
    with pytest.raises(ConfigurationError, match="loopback"):
        ReaderConfig(allowed_model_hosts=("127.0.0.1", host))


@pytest.mark.req("REQ-23")
def test_the_list_of_hosts_can_be_narrowed():
    assert ReaderConfig(allowed_model_hosts=("127.0.0.1",)).allowed_model_hosts == ("127.0.0.1",)
    assert ReaderConfig(allowed_model_hosts=("[::1]",)).allowed_model_hosts == ("[::1]",)
    with pytest.raises(NetworkBlockedError, match="allowed_model_hosts"):
        HttpProvider("http://localhost:11434", 10, allowed_hosts=("127.0.0.1",))


@pytest.mark.req("REQ-23")
def test_config_defaults():
    cfg = ReaderConfig()
    assert (cfg.num_ctx, cfg.max_tokens, cfg.keep_alive) == (8192, 4096, "5m")
    assert (cfg.model_timeout_s, cfg.text_timeout_s, cfg.max_concurrent_model_calls) == (600.0, 45.0, 1)
    assert "localhost" in cfg.allowed_model_hosts


@pytest.mark.req("REQ-23")
def test_ollama_token_counts():
    def handler(req):
        return httpx.Response(200, json={"message": {"content": '{"a": 1}'}, "prompt_eval_count": 11, "eval_count": 7})

    p = ollama(handler)
    r = p.vision(model="m", prompt="p", image_png=b"x")
    assert (r.prompt_tokens, r.completion_tokens) == (11, 7)
    assert p.complete_json(model="m", system="s", prompt="p", schema={}) == {"a": 1}
    assert p.last_usage == (11, 7)


@pytest.mark.req("REQ-23")
def test_ollama_token_counts_default_zero():
    p = ollama(lambda r: httpx.Response(200, json={"message": {"content": "x"}}))
    r = p.vision(model="m", prompt="p", image_png=b"x")
    assert (r.prompt_tokens, r.completion_tokens) == (0, 0)


@pytest.mark.req("REQ-23")
def test_openai_usage():
    def handler(req):
        return httpx.Response(200, json={"choices": [{"message": {"content": "{}"}}],
                                         "usage": {"prompt_tokens": 5, "completion_tokens": 3}})  # fmt: skip

    p = OpenAICompatProvider("http://127.0.0.1:1234", timeout=10, temperature=0, max_tokens=10,
                             transport=httpx.MockTransport(handler))  # fmt: skip
    assert p.vision(model="m", prompt="p", image_png=b"x").prompt_tokens == 5
    p.complete_json(model="m", system="s", prompt="p", schema={})
    assert p.last_usage == (5, 3)


@pytest.mark.req("REQ-22")
def test_gate_serialises_model_calls():
    local.configure_model_gate(1)
    active, peak, lock = 0, 0, threading.Lock()

    class Slow:
        def vision(self, **kw):
            nonlocal active, peak
            with lock:
                active += 1
                peak = max(peak, active)
            time.sleep(0.05)  # lint-tests: ok overlapping calls are the condition under test
            with lock:
                active -= 1
            return http.VisionResult(text="x")

    ocr = local.LocalVisionOCR(Slow())  # type: ignore
    page = PageImage(number=1, image_png=b"x")
    threads = [threading.Thread(target=ocr.transcribe, args=(page,), kwargs={"model": "qwen3.5:latest"})
               for _ in range(4)]  # fmt: skip
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert peak == 1


@pytest.mark.req("REQ-22")
def test_reconfiguring_gate_mid_flight_keeps_the_limit():
    local.configure_model_gate(1)
    active, peak, lock = 0, 0, threading.Lock()
    started, release = threading.Event(), threading.Event()

    class Blocking:
        def vision(self, **kw):
            nonlocal active, peak
            with lock:
                active += 1
                peak = max(peak, active)
            started.set()
            release.wait(timeout=0.3)
            with lock:
                active -= 1
            return http.VisionResult(text="x")

    page = PageImage(number=1, image_png=b"x")
    ocr = local.LocalVisionOCR(Blocking())  # type: ignore
    kwargs = {"model": "qwen3.5:latest"}
    first = threading.Thread(target=ocr.transcribe, args=(page,), kwargs=kwargs)
    first.start()
    assert started.wait(timeout=2)
    local.configure_model_gate(1)
    second = threading.Thread(target=ocr.transcribe, args=(page,), kwargs=kwargs)
    second.start()
    release.wait(timeout=0.1)
    release.set()
    first.join()
    second.join()
    assert peak == 1


@pytest.mark.req("REQ-22")
def test_gate_limit_can_grow_and_shrink():
    local.configure_model_gate(2)
    assert local._gate.limit == 2
    local.configure_model_gate(0)
    assert local._gate.limit == 1


@pytest.mark.req("REQ-23")
def test_read_timeout_is_a_timeout_not_unreachable():
    def timeout(req):
        raise httpx.ReadTimeout("slow")

    with pytest.raises(http.ProviderTimeout, match="timed out") as info:
        ollama(timeout).list_models()
    assert "unreachable" not in str(info.value)


@pytest.mark.req("REQ-23")
def test_read_timeout_fails_the_page_not_the_job():
    from domain.kernel.errors import ModelCallFailed, ModelUnavailable

    def timeout(req):
        raise httpx.ReadTimeout("slow")

    ocr = local.LocalVisionOCR(ollama(timeout))
    page = PageImage(number=1, image_png=b"x")
    with pytest.raises(ModelCallFailed) as info:
        ocr.transcribe(page, model="m")
    assert not isinstance(info.value, ModelUnavailable)


@pytest.mark.req("REQ-23")
def test_connect_error_stays_unavailable():
    from domain.kernel.errors import ModelUnavailable

    def refused(req):
        raise httpx.ConnectError("refused")

    with pytest.raises(ModelUnavailable):
        local.LocalVisionOCR(ollama(refused)).transcribe(PageImage(number=1, image_png=b"x"), model="m")


def _captured_options(call):
    seen = []

    def handler(request):
        seen.append(json.loads(request.content))
        return httpx.Response(200, json={"message": {"content": "{}"}})

    call(ollama(handler))
    return seen[-1]["options"]


@pytest.mark.req("REQ-23")
@pytest.mark.parametrize(
    "call",
    [
        lambda p: p.vision(model="m", prompt="p", image_png=b"x"),
        lambda p: p.complete_json(model="m", system="s", prompt="p", schema={}),
    ],
)
def test_ollama_pins_sampling_options(call):
    options = _captured_options(call)
    assert options["presence_penalty"] == 0
    assert options["frequency_penalty"] == 0
    assert options["repeat_penalty"] == 1.0
    assert options["seed"] == 0
    assert options["num_ctx"] == 8192
    assert options["num_predict"] == 4096
