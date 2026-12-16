from __future__ import annotations

from collections.abc import Callable

import httpx
import pytest

from ops.gateway import Completion, GatewayError, HttpModelClient, ModelCall, ModelClient, codes
from ops.gateway.fakes import FakeModelClient

pytestmark = pytest.mark.req("REQ-22")

CALL = ModelCall(base_url="http://127.0.0.1:11434", model="qwen3.5:latest", prompt="read", key="test-key-value")
ANSWER = Completion("ok", in_tokens=7, out_tokens=3)


def _reply(request: httpx.Request, fault: str) -> httpx.Response:
    if fault == "timeout":
        raise httpx.ReadTimeout("slow", request=request)
    if fault == "down":
        raise httpx.ConnectError("refused", request=request)
    if fault == "status":
        return httpx.Response(500, json={"error": "fake fault"})
    if fault == "shape":
        return httpx.Response(200, json={"choices": []})
    usage = {"prompt_tokens": ANSWER.in_tokens, "completion_tokens": ANSWER.out_tokens}
    return httpx.Response(200, json={"choices": [{"message": {"content": ANSWER.text}}], "usage": usage})


def _real(fault: str) -> ModelClient:
    transport = httpx.MockTransport(lambda request: _reply(request, fault))
    return HttpModelClient(httpx.Client(transport=transport, trust_env=False))


FAULT_CODES = {
    "timeout": codes.TIMEOUT,
    "down": codes.MODEL_UNAVAILABLE,
    "status": codes.MODEL_ERROR,
    "shape": codes.MODEL_ERROR,
}


def _fake(fault: str) -> ModelClient:
    if fault:
        return FakeModelClient(error=GatewayError(FAULT_CODES[fault]))
    return FakeModelClient(ANSWER)


CLIENTS: dict[str, Callable[[str], ModelClient]] = {"fake": _fake, "real": _real}


@pytest.mark.parametrize("kind", sorted(CLIENTS))
def test_a_client_gives_the_text_and_the_token_counts(kind: str) -> None:
    assert CLIENTS[kind]("").complete(CALL, 5.0) == ANSWER


@pytest.mark.parametrize("kind", sorted(CLIENTS))
@pytest.mark.parametrize("fault", sorted(FAULT_CODES))
def test_a_client_fault_gives_a_stable_code(kind: str, fault: str) -> None:
    with pytest.raises(GatewayError) as caught:
        CLIENTS[kind](fault).complete(CALL, 5.0)
    assert caught.value.code == FAULT_CODES[fault]


def test_the_real_client_sends_the_key_only_as_a_bearer_header() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return _reply(request, "")

    client = HttpModelClient(httpx.Client(transport=httpx.MockTransport(handler), trust_env=False))
    client.complete(CALL, 5.0)
    client.complete(ModelCall(base_url=CALL.base_url, model=CALL.model, prompt="read"), 5.0)
    assert seen[0].headers["authorization"] == "Bearer test-key-value"
    assert "authorization" not in seen[1].headers
    assert str(seen[0].url) == "http://127.0.0.1:11434/v1/chat/completions"
    assert "test-key-value" not in repr(CALL)


@pytest.mark.parametrize("given", [{"trust_env": True}, {"follow_redirects": True}])
def test_the_real_client_refuses_an_http_client_that_reads_env_or_follows_redirects(given: dict) -> None:
    with pytest.raises(GatewayError) as caught:
        HttpModelClient(httpx.Client(**{"trust_env": False, **given}))
    assert caught.value.code == codes.BAD_CONFIG
