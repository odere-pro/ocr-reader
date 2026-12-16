from __future__ import annotations

import pytest

from ops.frames import FrameError, FramesConfig, codes

pytestmark = pytest.mark.req("REQ-19")


def test_an_empty_mapping_gives_the_defaults() -> None:
    assert FramesConfig.from_mapping({}) == FramesConfig()


def test_a_mapping_sets_each_value() -> None:
    given = {"version": 2, "max_header_bytes": 100, "max_payload_bytes": 200}
    assert FramesConfig.from_mapping(given) == FramesConfig(version=2, max_header_bytes=100, max_payload_bytes=200)


@pytest.mark.parametrize(
    "given",
    [
        {"version": 0},
        {"version": True},
        {"version": "1"},
        {"max_header_bytes": -1},
        {"max_header_bytes": 2**32},
        {"max_payload_bytes": 1.5},
        {"other": 1},
    ],
)
def test_a_bad_value_is_a_configuration_error(given: dict) -> None:
    with pytest.raises(FrameError) as caught:
        FramesConfig.from_mapping(given)
    assert caught.value.code == codes.BAD_CONFIG
