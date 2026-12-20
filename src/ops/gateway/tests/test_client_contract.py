from __future__ import annotations

import pytest

from ops.gateway import Completion, GatewayError, ModelCall, codes
from ops.gateway.fakes import FakeModelClient

pytestmark = pytest.mark.req("REQ-22")

CALL = ModelCall(base_url="http://127.0.0.1:11434", model="qwen3.5:latest", prompt="read", key="test-key-value")
ANSWER = Completion("ok", in_tokens=7, out_tokens=3)
FAULT_CODES = (codes.TIMEOUT, codes.MODEL_UNAVAILABLE, codes.MODEL_ERROR)


def test_the_fake_client_gives_the_text_and_the_token_counts() -> None:
    assert FakeModelClient(ANSWER).complete(CALL, 5.0) == ANSWER


@pytest.mark.parametrize("code", FAULT_CODES)
def test_a_fake_client_fault_gives_a_stable_code(code: str) -> None:
    with pytest.raises(GatewayError) as caught:
        FakeModelClient(error=GatewayError(code)).complete(CALL, 5.0)
    assert caught.value.code == code


def test_a_model_call_repr_holds_no_key() -> None:
    assert "test-key-value" not in repr(CALL)
