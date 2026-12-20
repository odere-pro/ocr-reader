from __future__ import annotations

import hashlib
import threading

import pytest

from ops.gateway import Completion, Gateway, GatewayConfig, GatewayError, RouteConfig, Usage, codes
from ops.gateway.fakes import FakeClock, FakeModelClient

pytestmark = pytest.mark.req("REQ-22")

SYNTHETIC = hashlib.sha256(b"synthetic statement").hexdigest()
REAL = hashlib.sha256(b"a real statement").hexdigest()
LOCAL = RouteConfig(base_url="http://127.0.0.1:11434", price_in=0.0)
EVAL = RouteConfig(
    base_url="https://router.example/api", use="eval", key_env="ROUTER_API_KEY", price_in=2.0, price_out=6.0
)


def _config(**given: object) -> GatewayConfig:
    values: dict[str, object] = {
        "routes": {"local": LOCAL, "router": EVAL},
        "eval_hosts": frozenset({"router.example"}),
        "eval_digests": frozenset({SYNTHETIC}),
        **given,
    }
    return GatewayConfig(**values)  # type: ignore[arg-type]


def _call(gateway: Gateway, route: str = "local", digest: str = SYNTHETIC) -> Completion:
    return gateway.call(route, model="qwen3.5:latest", prompt="read the page", input_sha256=digest)


def _refused(gateway: Gateway, route: str, digest: str = SYNTHETIC) -> str:
    with pytest.raises(GatewayError) as caught:
        _call(gateway, route, digest)
    return caught.value.code


def test_a_local_route_answers_and_counts_tokens() -> None:
    client = FakeModelClient(Completion("ok", in_tokens=10, out_tokens=4))
    gateway = Gateway(_config(), client)
    assert _call(gateway).text == "ok"
    assert gateway.usage() == Usage(calls=1, in_tokens=10, out_tokens=4, cost=0.0)
    assert client.calls[0].base_url == "http://127.0.0.1:11434"


@pytest.mark.parametrize("url", ["http://10.0.0.5:11434", "http://127.0.0.2:11434", "https://router.example/api"])
def test_the_door_refuses_an_app_route_off_loopback_before_any_call(url: str) -> None:
    client = FakeModelClient()
    gateway = Gateway(_config(routes={"local": RouteConfig(base_url=url)}), client)
    assert _refused(gateway, "local") == codes.ROUTE_REFUSED
    assert client.calls == []


def test_the_door_refuses_an_unknown_route() -> None:
    client = FakeModelClient()
    assert _refused(Gateway(_config(), client), "elsewhere") == codes.ROUTE_REFUSED
    assert client.calls == []


@pytest.mark.parametrize(
    ("profile", "digest", "hosts"),
    [("app", SYNTHETIC, {"router.example"}), ("eval", REAL, {"router.example"}), ("eval", SYNTHETIC, set())],
)
def test_the_eval_route_opens_only_for_the_eval_profile_and_a_listed_digest(
    profile: str, digest: str, hosts: set[str]
) -> None:
    client = FakeModelClient()
    gateway = Gateway(_config(profile=profile, eval_hosts=frozenset(hosts)), client, keys={"ROUTER_API_KEY": "k"})
    assert _refused(gateway, "router", digest) == codes.ROUTE_REFUSED
    assert client.calls == []


def test_the_eval_route_with_its_key_answers_and_counts_cost() -> None:
    client = FakeModelClient(Completion("ok", in_tokens=1_000_000, out_tokens=500_000))
    gateway = Gateway(_config(profile="eval"), client, keys={"ROUTER_API_KEY": "k"})
    assert _call(gateway, "router").text == "ok"
    assert client.calls[0].key == "k"
    assert gateway.usage().cost == pytest.approx(5.0)


@pytest.mark.parametrize("keys", [{}, {"ROUTER_API_KEY": ""}, {"ROUTER_API_KEY": "  "}])
def test_a_missing_key_is_flagged_and_no_default_key_is_used(keys: dict[str, str]) -> None:
    client = FakeModelClient()
    gateway = Gateway(_config(profile="eval"), client, keys=keys)
    assert gateway.missing_keys() == ("router",)
    assert _refused(gateway, "router") == codes.KEY_MISSING
    assert client.calls == []


def test_a_held_call_gives_timeout_after_one_call() -> None:
    release = threading.Event()
    client = FakeModelClient(hold=release)
    gateway = Gateway(_config(time_limit_s=0.2), client)
    assert _refused(gateway, "local") == codes.TIMEOUT
    assert len(client.calls) == 1
    release.set()


def test_with_limit_one_a_second_call_waits_for_the_held_slot() -> None:
    release = threading.Event()
    client = FakeModelClient(hold=release)
    gateway = Gateway(_config(max_concurrent_calls=1), client)
    threads = [threading.Thread(target=_call, args=(gateway,)) for _ in range(4)]
    for thread in threads:
        thread.start()
    assert client.entered.wait(5.0)
    assert len(client.calls) == 1
    release.set()
    for thread in threads:
        thread.join(5.0)
    assert client.most_at_once == 1
    assert gateway.usage().calls == 4


def test_a_call_waiting_for_a_held_slot_times_out_and_the_slot_stays_held() -> None:
    release = threading.Event()
    client = FakeModelClient(hold=release)
    gateway = Gateway(_config(time_limit_s=0.1), client)
    assert _refused(gateway, "local") == codes.TIMEOUT
    assert _refused(gateway, "local") == codes.TIMEOUT
    assert len(client.calls) == 1
    release.set()


@pytest.mark.parametrize(("error", "code"), [(GatewayError(codes.MODEL_UNAVAILABLE), codes.MODEL_UNAVAILABLE)])
def test_a_client_fault_keeps_its_code(error: GatewayError, code: str) -> None:
    gateway = Gateway(_config(), FakeModelClient(error=error))
    assert _refused(gateway, "local") == code


def test_an_unexpected_client_fault_is_a_model_error() -> None:
    gateway = Gateway(_config(), FakeModelClient(error=RuntimeError("boom")))
    assert _refused(gateway, "local") == codes.MODEL_ERROR
    assert gateway.usage().calls == 0


def test_the_time_limit_reads_the_clock_port() -> None:
    clock = FakeClock(now=100.0)
    gateway = Gateway(_config(), FakeModelClient(), clock=clock)
    _call(gateway)
    assert clock.reads >= 1


def test_a_shorter_call_limit_wins_over_the_gateway_limit() -> None:
    release = threading.Event()
    client = FakeModelClient(hold=release)
    gateway = Gateway(_config(time_limit_s=60.0), client)
    with pytest.raises(GatewayError) as caught:
        gateway.call("local", model="m", prompt="p", input_sha256=SYNTHETIC, time_limit_s=0.1)
    release.set()
    assert caught.value.code == codes.TIMEOUT
    assert len(client.calls) == 1


def test_no_time_left_gives_timeout_before_any_call() -> None:
    client = FakeModelClient()
    gateway = Gateway(_config(), client)
    with pytest.raises(GatewayError) as caught:
        gateway.call("local", model="m", prompt="p", input_sha256=SYNTHETIC, time_limit_s=0.0)
    assert caught.value.code == codes.TIMEOUT
    assert client.calls == []
