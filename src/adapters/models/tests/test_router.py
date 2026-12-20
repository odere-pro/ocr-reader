from __future__ import annotations

import json
from collections.abc import Callable

import httpx
import pytest

from adapters.models.http import ProviderAnswerError, ProviderError, ProviderTimeout
from adapters.models.router import RouterProvider
from domain.kernel.errors import ConfigurationError

pytestmark = pytest.mark.req("REQ-22")

URL = "https://router.example/api/v1"
PROVIDER = {"data_collection": "deny", "zdr": True}


def _router(handler: Callable[[httpx.Request], httpx.Response], key: str = "k") -> RouterProvider:
    transport = httpx.MockTransport(handler)
    return RouterProvider(URL, key=key, provider=PROVIDER, timeout=1.0, max_tokens=64, transport=transport)


def _answer(content: str) -> Callable[[httpx.Request], httpx.Response]:
    def handler(sent: httpx.Request) -> httpx.Response:
        usage = {"prompt_tokens": 3, "completion_tokens": 2}
        return httpx.Response(200, json={"choices": [{"message": {"content": content}}], "usage": usage})

    return handler


def _raises(error: Exception) -> Callable[[httpx.Request], httpx.Response]:
    def handler(sent: httpx.Request) -> httpx.Response:
        raise error

    return handler


def test_a_plain_http_url_is_refused() -> None:
    with pytest.raises(ConfigurationError):
        RouterProvider("http://router.example/api/v1", key="k", provider={}, timeout=1.0, max_tokens=1)


def test_a_json_call_sends_the_provider_rules_and_counts_tokens() -> None:
    seen: list[httpx.Request] = []

    def handler(sent: httpx.Request) -> httpx.Response:
        seen.append(sent)
        return _answer('{"columns": []}')(sent)

    router = _router(handler)
    assert router.complete_json(model="m", system="s", prompt="p", schema={}) == {"columns": []}
    assert router.last_usage == (3, 2)
    assert seen[0].url.path == "/api/v1/chat/completions"
    assert json.loads(seen[0].content)["provider"] == PROVIDER


def test_no_key_sends_no_authorization_header() -> None:
    seen: list[httpx.Request] = []

    def handler(sent: httpx.Request) -> httpx.Response:
        seen.append(sent)
        return _answer("| a |")(sent)

    assert _router(handler, key=" ").vision(model="m", prompt="p", image_png=b"x").text == "| a |"
    assert "Authorization" not in seen[0].headers


def test_the_router_lists_no_models_and_says_it_runs_remotely() -> None:
    router = _router(_answer(""))
    assert router.list_models() == []
    assert router.runs_remotely("m") is True


@pytest.mark.parametrize(
    ("handler", "error"),
    [
        (_raises(httpx.ReadTimeout("late")), ProviderTimeout),
        (_raises(httpx.ConnectError("down")), ProviderError),
        (lambda sent: httpx.Response(500, text="no"), ProviderAnswerError),
        (lambda sent: httpx.Response(200, text="not json"), ProviderAnswerError),
    ],
)
def test_a_failed_call_raises_one_provider_error_and_no_second_try(
    handler: Callable[[httpx.Request], httpx.Response], error: type[Exception]
) -> None:
    calls: list[int] = []

    def counted(sent: httpx.Request) -> httpx.Response:
        calls.append(1)
        return handler(sent)

    with pytest.raises(error):
        _router(counted).vision(model="m", prompt="p", image_png=b"x")
    assert len(calls) == 1
