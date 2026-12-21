from __future__ import annotations

import pytest

from ops.secure import SecureConfig, SecureError, codes

pytestmark = pytest.mark.req("REQ-23")


def test_an_empty_mapping_gives_the_defaults() -> None:
    assert SecureConfig.from_mapping({}) == SecureConfig()


def test_a_mapping_sets_each_value() -> None:
    given = {
        "allowed_hosts": ["127.0.0.1"],
        "max_body_bytes": 10,
        "max_frame_bytes": 20,
        "socket_mode": 0o600,
        "socket_uid": 501,
        "socket_gid": 20,
    }
    config = SecureConfig.from_mapping(given)
    assert config.allowed_hosts == frozenset({"127.0.0.1"})
    assert (config.max_body_bytes, config.max_frame_bytes, config.socket_mode) == (10, 20, 0o600)
    assert (config.socket_uid, config.socket_gid) == (501, 20)


@pytest.mark.parametrize(
    "given",
    [
        {"allowed_hosts": ["10.0.0.1"]},
        {"allowed_hosts": "127.0.0.1"},
        {"allowed_hosts": []},
        {"allowed_hosts": [1]},
        {"max_body_bytes": 0},
        {"max_frame_bytes": True},
        {"socket_mode": 0o666},
        {"socket_mode": 0o4660},
        {"socket_uid": -1},
        {"socket_gid": "20"},
        {"other": 1},
    ],
)
def test_a_bad_value_is_a_configuration_error(given: dict) -> None:
    with pytest.raises(SecureError) as caught:
        SecureConfig.from_mapping(given)
    assert caught.value.code == codes.BAD_CONFIG
