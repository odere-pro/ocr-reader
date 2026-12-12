"""Providers accept an injected httpx.Client; only a client a provider created is closed by it."""

from __future__ import annotations

from typing import Any, cast

import httpx
import pytest

from adapters.models import make_client
from adapters.models.http import HttpProvider, new_http_client
from adapters.models.ollama import OllamaProvider


def _ollama(client: httpx.Client, timeout: float = 30.0) -> OllamaProvider:
    return OllamaProvider("http://127.0.0.1:11434", timeout=timeout, temperature=0.0, num_ctx=1024, max_tokens=16,
                          keep_alive="1m", think=False, client=client)  # fmt: skip


@pytest.mark.req("REQ-23")
def test_injected_client_is_used_and_not_closed_by_provider():
    seen: list[float | None] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.extensions["timeout"]["read"])
        return httpx.Response(200, json={"models": []})

    shared = new_http_client("http://127.0.0.1:11434")
    provider = _ollama(shared, timeout=7.0)
    shared._transport = httpx.MockTransport(handler)  # swapped after the provider's checks ran
    assert provider._client is shared
    provider.list_models()
    provider.close()
    assert not shared.is_closed  # the owner closes a shared client
    assert seen == [7.0]  # per-request timeout from the provider, not the client default
    shared.close()


@pytest.mark.req("REQ-23")
def test_provider_closes_a_client_it_created():
    provider = HttpProvider("http://127.0.0.1:11434", 5.0)
    provider.close()
    assert provider._client.is_closed


@pytest.mark.req("REQ-23")
def test_make_client_forwards_client():
    shared = new_http_client("http://127.0.0.1:11434")
    for kind in ("ollama", "openai"):
        assert make_client(kind, "http://127.0.0.1:11434", client=shared)._client is shared  # type: ignore[arg-type]
    shared.close()


@pytest.mark.req("REQ-23")
def test_build_service_shares_one_client_and_closes_it_once(tmp_path):
    from ocr_reader import ReaderConfig, build_service

    cfg = ReaderConfig(provider="openai", out_dir=tmp_path / "out", recipes_dir=tmp_path / "recipes",
                       verify_model_server=False)  # fmt: skip
    svc = build_service(cfg)
    assert svc.ocr is not None
    assert svc.llm is not None
    vision, text = cast(Any, svc.ocr).provider, cast(Any, svc.llm).provider
    assert isinstance(vision._client, httpx.Client)
    assert vision._client is text._client
    assert not vision._owns_client
    assert not text._owns_client
    svc.close()
    assert vision._client.is_closed


URL = "http://127.0.0.1:11434"


def _bad_clients() -> dict[str, httpx.Client]:
    return {
        "base_url": httpx.Client(base_url="http://example.com", trust_env=False, follow_redirects=False),
        "redirects": httpx.Client(base_url=URL, trust_env=False, follow_redirects=True),
        "trust_env": httpx.Client(base_url=URL, trust_env=True, follow_redirects=False),
        "transport": httpx.Client(
            base_url=URL,
            trust_env=False,
            follow_redirects=False,
            transport=httpx.MockTransport(lambda r: httpx.Response(200)),
        ),
    }


@pytest.mark.req("REQ-23")
@pytest.mark.parametrize("flaw", ["base_url", "redirects", "trust_env", "transport"])
def test_injected_client_that_bypasses_the_guards_is_rejected(flaw):
    client = _bad_clients()[flaw]
    with pytest.raises(ValueError, match=flaw.replace("_", "[_ ]")):
        HttpProvider(URL, 5.0, client=client)
    client.close()


@pytest.mark.req("REQ-23")
def test_injected_client_with_matching_url_and_trailing_slash_is_accepted():
    client = new_http_client(URL + "/")
    assert HttpProvider(URL, 5.0, client=client)._client is client
    client.close()
