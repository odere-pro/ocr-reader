from __future__ import annotations

import json
from pathlib import Path

import pytest

from ops.frames import Frame, FrameError, FramesConfig, codes, decode, encode

pytestmark = pytest.mark.req("REQ-19")

VECTOR_FILE = Path(__file__).parents[4] / "tests" / "fixtures" / "frame_vectors.json"
VECTORS = json.loads(VECTOR_FILE.read_text(encoding="utf-8"))
CONFIG = FramesConfig()


def _frame(vector: dict) -> Frame:
    return Frame(vector["header"], bytes.fromhex(vector["payload_hex"]))


@pytest.mark.parametrize("vector", VECTORS["frames"], ids=lambda v: v["name"])
def test_encode_gives_the_fixed_bytes(vector: dict) -> None:
    assert encode(_frame(vector), CONFIG).hex() == vector["bytes_hex"]


@pytest.mark.parametrize("vector", VECTORS["frames"], ids=lambda v: v["name"])
def test_decode_reads_the_fixed_bytes_back(vector: dict) -> None:
    assert decode(bytes.fromhex(vector["bytes_hex"]), CONFIG) == _frame(vector)


@pytest.mark.parametrize("vector", VECTORS["refused"], ids=lambda v: v["name"])
def test_a_bad_frame_gives_its_stable_code(vector: dict) -> None:
    with pytest.raises(FrameError) as caught:
        decode(bytes.fromhex(vector["bytes_hex"]), CONFIG)
    assert caught.value.code == vector["code"]


def test_a_frame_of_an_unknown_version_is_refused() -> None:
    data = encode(Frame({"op": "ping"}), FramesConfig(version=2))
    with pytest.raises(FrameError) as caught:
        decode(data, CONFIG)
    assert caught.value.code == codes.PROTOCOL_MISMATCH


def test_a_payload_over_the_limit_is_refused_on_both_sides() -> None:
    small = FramesConfig(max_payload_bytes=4)
    with pytest.raises(FrameError) as caught:
        encode(Frame({"op": "parse"}, b"12345"), small)
    assert caught.value.code == codes.FRAME_TOO_LARGE
    with pytest.raises(FrameError) as caught:
        decode(encode(Frame({"op": "parse"}, b"12345"), CONFIG), small)
    assert caught.value.code == codes.FRAME_TOO_LARGE


def test_a_header_over_the_limit_is_refused() -> None:
    with pytest.raises(FrameError) as caught:
        encode(Frame({"op": "x" * 100}), FramesConfig(max_header_bytes=32))
    assert caught.value.code == codes.FRAME_TOO_LARGE


@pytest.mark.parametrize("header", [{"version": 1}, {"size": 3}, {"op": float("nan")}, {"op": object()}])
def test_a_header_that_cannot_be_sent_is_refused(header: dict) -> None:
    with pytest.raises(FrameError) as caught:
        encode(Frame(header), CONFIG)
    assert caught.value.code == codes.BAD_FRAME


def test_bytes_after_the_frame_are_refused() -> None:
    with pytest.raises(FrameError) as caught:
        decode(encode(Frame({"op": "ping"}), CONFIG) + b"!", CONFIG)
    assert caught.value.code == codes.BAD_FRAME


def test_no_bytes_is_not_a_frame() -> None:
    with pytest.raises(FrameError) as caught:
        decode(b"", CONFIG)
    assert caught.value.code == codes.BAD_FRAME
