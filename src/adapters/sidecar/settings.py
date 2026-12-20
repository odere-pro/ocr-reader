from __future__ import annotations

import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, fields
from pathlib import Path
from typing import Any, Literal

from domain.kernel.errors import ConfigurationError

PROVIDERS = frozenset({"ollama", "openai", "none"})
PROFILES = frozenset({"app", "eval"})
DEFAULT_HOSTS = ("127.0.0.1", "::1", "localhost")
DEFAULT_SERVERS = ("ollama", "llama-server", "llama-cpp-server", "LM Studio", "lms", "mlx_lm.server")
_PATHS = ("out_dir", "run_db")


@dataclass(frozen=True)
class SidecarSettings:
    provider: Literal["ollama", "openai", "none"] = "ollama"
    base_url: str | None = None
    text_timeout_s: float = 45.0
    num_ctx: int = 8192
    max_tokens: int = 4096
    model_timeout_s: float = 600.0
    keep_alive: str = "5m"
    max_concurrent_model_calls: int = 1
    allowed_model_hosts: tuple[str, ...] = DEFAULT_HOSTS
    think: bool | None = False
    out_dir: Path = Path("out")
    run_db: Path | None = None
    content_free_log: bool = False
    verify_model_server: bool = True
    model_digests: dict[str, str | None] | None = None
    allowed_model_servers: tuple[str, ...] = DEFAULT_SERVERS
    profile: Literal["app", "eval"] = "app"

    def __post_init__(self) -> None:
        if self.provider not in PROVIDERS:
            raise ConfigurationError(f"the sidecar needs a model provider in {sorted(PROVIDERS)}")
        if self.max_concurrent_model_calls < 1 or self.model_timeout_s <= 0:
            raise ConfigurationError("the sidecar needs a positive time limit and call count")
        if self.profile not in PROFILES:
            raise ConfigurationError(f"the sidecar needs a profile in {sorted(PROFILES)}")

    @classmethod
    def from_mapping(cls, mapping: Mapping[str, Any]) -> SidecarSettings:
        names = {f.name for f in fields(cls)}
        given = {name: mapping[name] for name in names if name in mapping}
        for name in ("allowed_model_hosts", "allowed_model_servers"):
            if name in given:
                given[name] = tuple(given[name])
        for name in _PATHS:
            if given.get(name) is not None:
                given[name] = Path(given[name]).expanduser()
        return cls(**given)

    @classmethod
    def from_toml(cls, path: Path | str) -> SidecarSettings:
        try:
            data = tomllib.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, tomllib.TOMLDecodeError) as exc:
            raise ConfigurationError(f"the sidecar cannot read its config: {type(exc).__name__}") from exc
        return cls.from_mapping(data)
