from __future__ import annotations

import hashlib

import pytest

from ops.gateway import GatewayConfig, GatewayError, RouteConfig, codes

pytestmark = pytest.mark.req("REQ-32")

DIGEST = hashlib.sha256(b"synthetic").hexdigest()


def test_a_mapping_gives_routes_and_limits() -> None:
    config = GatewayConfig.from_mapping(
        {
            "profile": "eval",
            "routes": {
                "local": {"base_url": "http://127.0.0.1:11434"},
                "router": {"base_url": "https://router.example/api", "use": "eval", "key_env": "ROUTER_API_KEY"},
            },
            "eval_hosts": ["Router.Example"],
            "eval_digests": [DIGEST],
            "max_concurrent_calls": 2,
            "time_limit_s": 30,
        }
    )
    assert config.routes["local"] == RouteConfig(base_url="http://127.0.0.1:11434")
    assert config.routes["router"].key_env == "ROUTER_API_KEY"
    assert (config.profile, config.max_concurrent_calls, config.time_limit_s) == ("eval", 2, 30.0)
    assert config.eval_hosts == frozenset({"router.example"})
    assert config.eval_digests == frozenset({DIGEST})


def test_an_empty_mapping_gives_the_app_defaults() -> None:
    config = GatewayConfig.from_mapping({})
    assert (config.profile, config.max_concurrent_calls, dict(config.routes)) == ("app", 1, {})


@pytest.mark.parametrize(
    "given",
    [
        {"profile": "prod"},
        {"routes": []},
        {"routes": {"x": "http://127.0.0.1"}},
        {"routes": {"x": {"base_url": "http://127.0.0.1", "use": "other"}}},
        {"routes": {"x": {"base_url": "127.0.0.1"}}},
        {"routes": {"x": {"base_url": "http://127.0.0.1", "price_in": -1}}},
        {"routes": {"x": {"base_url": "http://127.0.0.1", "key_env": 3}}},
        {"routes": {"x": {"base_url": "http://127.0.0.1", "other": 1}}},
        {"eval_digests": ["abc"]},
        {"eval_digests": "abc"},
        {"eval_hosts": [""]},
        {"max_concurrent_calls": 0},
        {"max_concurrent_calls": True},
        {"time_limit_s": 0},
        {"time_limit_s": float("inf")},
        {"allowed_hosts": ["10.0.0.1"]},
        {"other": 1},
    ],
)
def test_a_bad_value_is_a_configuration_error(given: dict) -> None:
    with pytest.raises(GatewayError) as caught:
        GatewayConfig.from_mapping(given)
    assert caught.value.code == codes.BAD_CONFIG
