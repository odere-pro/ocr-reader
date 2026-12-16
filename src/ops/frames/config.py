from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, fields

from ops.frames.codes import BAD_CONFIG
from ops.frames.errors import FrameError

DEFAULT_VERSION = 1
DEFAULT_MAX_HEADER_BYTES = 64 * 1024
DEFAULT_MAX_PAYLOAD_BYTES = 256 * 1024 * 1024
MAX_LENGTH = 2**32 - 1


def _is_count(value: object) -> bool:
    return type(value) is int and 0 < value <= MAX_LENGTH


@dataclass(frozen=True)
class FramesConfig:
    version: int = DEFAULT_VERSION
    max_header_bytes: int = DEFAULT_MAX_HEADER_BYTES
    max_payload_bytes: int = DEFAULT_MAX_PAYLOAD_BYTES

    def __post_init__(self) -> None:
        if not all(_is_count(value) for value in (self.version, self.max_header_bytes, self.max_payload_bytes)):
            raise FrameError(BAD_CONFIG)

    @classmethod
    def from_mapping(cls, mapping: Mapping[str, object]) -> FramesConfig:
        names = {f.name for f in fields(cls)}
        if set(mapping) - names:
            raise FrameError(BAD_CONFIG)
        given = {name: mapping[name] for name in names if name in mapping}
        return cls(**given)  # type: ignore[arg-type]
