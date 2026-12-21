from __future__ import annotations

import pytest

from ops.secure import SecureConfig, SecureError, check_body, check_frame, codes, is_loopback_host, require_local_url

pytestmark = pytest.mark.req("REQ-23")

CONFIG = SecureConfig()


@pytest.mark.parametrize(
    ("host", "loopback"),
    [
        ("127.0.0.1", True),
        ("127.8.9.10", True),
        ("::1", True),
        ("[::1]", True),
        ("::ffff:127.0.0.1", True),
        ("LOCALHOST", True),
        (b"localhost", True),
        ("fe80::1%lo0", False),
        ("10.0.0.1", False),
        ("example.org", False),
        ("", False),
        (None, False),
    ],
)
def test_only_a_loopback_host_counts_as_loopback(host: str | bytes | None, loopback: bool) -> None:
    assert is_loopback_host(host) is loopback


@pytest.mark.parametrize("url", ["http://127.0.0.1:11434", "https://localhost/v1", "http://[::1]:8080/x"])
def test_a_local_url_on_the_list_passes(url: str) -> None:
    assert require_local_url(url, CONFIG) == url


@pytest.mark.parametrize(
    "url",
    ["http://10.0.0.1:11434", "ftp://127.0.0.1/x", "127.0.0.1:11434", "http://", "http://127.0.0.2:11434"],
)
def test_a_url_off_the_list_is_refused(url: str) -> None:
    with pytest.raises(SecureError) as caught:
        require_local_url(url, CONFIG)
    assert caught.value.code == codes.HOST_REFUSED


def test_a_body_and_a_frame_over_their_limits_are_refused() -> None:
    config = SecureConfig(max_body_bytes=10, max_frame_bytes=20)
    check_body(10, config)
    check_frame(20, config)
    for check, size in ((check_body, 11), (check_frame, 21)):
        with pytest.raises(SecureError) as caught:
            check(size, config)
        assert caught.value.code == codes.TOO_LARGE
