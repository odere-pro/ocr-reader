from __future__ import annotations

import platform
import sys
import time
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Annotated, Any, Literal

import defusedxml
from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from adapters.banks.toml_registry import TomlBankRegistry
from adapters.no_model import NoModelOCR
from adapters.readers import FileReader
from adapters.readers.images import pixel_budget
from adapters.recipes import FsRecipeStore, MemoryRecipeStore
from adapters.sidecar.wire import SOCKET_ENV
from adapters.store.capped import CappedArtifactStore
from adapters.store.discard import DiscardArtifactStore
from adapters.store.fs import RUNS_FILE, FsArtifactStore
from adapters.telemetry.private import traced
from adapters.telemetry.sinks import JsonlEventSink, LoggingEventSink, MultiEventSink
from application.pipeline import ParseStatementService, SurfaceViews
from application.ports.settings import DEFAULT_MODEL, EngineSettings, KeepFiles
from domain.kernel.errors import ConfigurationError, LocalModelName
from domain.kernel.report import EnvironmentInfo
from security import install_network_guard, is_loopback_host, network_guard_active


class SystemClock:
    def now(self) -> datetime:
        return datetime.now(UTC)

    def monotonic(self) -> float:
        return time.monotonic()


def tool_version() -> str:
    try:
        return version("ocr-reader")
    except PackageNotFoundError:  # pragma: no cover
        return "0.0.0"


def _expand_home(path: Path) -> Path:
    try:
        return path.expanduser()
    except RuntimeError as exc:
        raise ValueError(str(exc)) from exc


UserPath = Annotated[Path, AfterValidator(_expand_home)]


def sidecar_socket_from(env: Mapping[str, str]) -> Path | None:
    return Path(found) if (found := env.get(SOCKET_ENV)) else None


def _loopback_only(hosts: tuple[str, ...]) -> tuple[str, ...]:
    if remote := [h for h in hosts if not is_loopback_host(h)]:
        raise ConfigurationError(f"allowed_model_hosts takes loopback hosts only, not {', '.join(remote)}")
    return hosts


LoopbackHosts = Annotated[tuple[str, ...], AfterValidator(_loopback_only)]


class ReaderConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: Literal["ollama", "openai", "none"] = "ollama"
    base_url: str | None = None
    model: LocalModelName = Field(
        default=DEFAULT_MODEL, description="One local model for images and text (docs/adr/0001)."
    )
    text_timeout_s: float = 45.0
    num_ctx: int = 8192
    max_tokens: int = 4096
    model_timeout_s: float = 600.0
    keep_alive: str = "5m"
    max_concurrent_model_calls: int = Field(default=1, ge=1, description="Process-wide cap on parallel model calls.")
    allowed_model_hosts: LoopbackHosts = ("127.0.0.1", "::1", "localhost")
    think: bool | None = False

    dpi: int = 200
    retry_dpi: int = 300
    max_image_side: int = 2000
    min_text_chars: int = 100
    max_bytes: int = 50 * 1024 * 1024
    ocr_retries: bool = True
    max_recipe_revisions: int = Field(default=2, ge=0, le=5)
    learn_recipes: bool = True

    out_dir: UserPath = Path("out")
    recipes_dir: UserPath = Field(
        default=Path("~/.ocr-reader/recipes"), validate_default=True, description="Learned recipes (TOML + sample)."
    )
    events_file: UserPath | None = Field(
        default=None, description="JSON-lines event log; default <out_dir>/events.jsonl"
    )
    run_db: UserPath | None = Field(
        default=None, description="SQLite run store (metrics, dashboard); default <out_dir>/ocr-reader.db"
    )
    record_runs: bool = True
    content_free_log: bool = Field(
        default=False, description="Container log: no file names, no event file, few jobs kept."
    )
    keep_files: KeepFiles = Field(
        default="problems",
        description="Raw upload and debug files on disk: failed and needs_review runs, every run, or none.",
    )
    extra_bank_registries: list[UserPath] = Field(default_factory=list)

    offline_guard: bool = False
    verify_model_server: bool = True
    model_digests: dict[str, str | None] | None = Field(
        default=None,
        description="Evaluated Ollama model digests; default docs/compliance/models.yaml (docs/models.md).",
    )
    allowed_model_servers: list[str] = Field(
        default_factory=lambda: ["ollama", "llama-server", "llama-cpp-server", "LM Studio", "lms", "mlx_lm.server"]
    )
    sidecar_socket: UserPath | None = Field(
        default=None, description="Sidecar Unix socket for model calls and runs; unset keeps them in this process."
    )

    @classmethod
    def from_toml(cls, path: Path | str, **overrides: Any) -> ReaderConfig:
        import tomllib

        data = tomllib.loads(Path(path).read_text(encoding="utf-8"))
        preset = data.pop("preset", None)
        merged = data | {k: v for k, v in overrides.items() if v is not None}
        return cls.m1_32gb(**merged) if preset == "m1-32gb" else cls(**merged)

    @classmethod
    def m1_32gb(cls, **overrides: Any) -> ReaderConfig:
        base = {"num_ctx": 8192, "keep_alive": "5m"}
        return cls(**(base | overrides))


@dataclass
class _Models:
    ocr: Any = None
    llm: Any = None
    provider: Any = None
    guard: Any = None
    closers: list[Any] = field(default_factory=list)
    checks: list[Any] = field(default_factory=list)


def _models(cfg: ReaderConfig, ocr: Any, llm: Any) -> _Models:
    if cfg.provider == "none":
        return _Models(ocr or NoModelOCR(), llm)
    from adapters.models import DEFAULT_URLS, make_client
    from adapters.models.digest import evaluated_digests
    from adapters.models.http import ModelServerCheck, check_model_host, new_http_client
    from adapters.models.local import LocalLanguageModel, LocalVisionOCR, ServerGuard, configure_model_gate

    configure_model_gate(cfg.max_concurrent_model_calls)
    url = cfg.base_url or DEFAULT_URLS[cfg.provider]
    guard = ServerGuard(url, tuple(cfg.allowed_model_servers), enabled=cfg.verify_model_server)
    out = _Models(ocr, llm, guard=guard)
    if ocr is not None and llm is not None:
        return out
    shared = new_http_client(check_model_host(url, tuple(cfg.allowed_model_hosts)))
    common: dict[str, Any] = {
        "num_ctx": cfg.num_ctx,
        "keep_alive": cfg.keep_alive,
        "think": cfg.think,
        "allowed_hosts": cfg.allowed_model_hosts,
        "client": shared,
    }
    out.provider = make_client(
        cfg.provider, cfg.base_url, timeout=cfg.model_timeout_s, max_tokens=cfg.max_tokens, **common
    )
    digest = evaluated_digests(cfg, out.provider)
    out.ocr = ocr or LocalVisionOCR(out.provider, guard=guard, digest=digest)
    out.closers = [out.provider.close, shared.close]
    out.checks = [ModelServerCheck(shared, cfg.provider)]
    if llm is None and cfg.model:
        text = make_client(cfg.provider, cfg.base_url, timeout=cfg.text_timeout_s, max_tokens=2048, **common)
        out.llm = LocalLanguageModel(text, guard=guard, digest=digest)
        out.closers.insert(0, text.close)
    return out


def _harden(cfg: ReaderConfig) -> None:
    defusedxml.defuse_stdlib()  # type: ignore[attr-defined]
    if cfg.offline_guard and not network_guard_active():
        install_network_guard()


def _reader(cfg: ReaderConfig) -> FileReader:
    return FileReader(
        dpi=cfg.dpi,
        max_side=cfg.max_image_side,
        min_text_chars=cfg.min_text_chars,
        max_bytes=cfg.max_bytes,
        max_pixels=pixel_budget(cfg.num_ctx),
    )


def _environment(cfg: ReaderConfig, models: _Models) -> EnvironmentInfo:
    ver = getattr(models.provider, "version", lambda: None)() if models.provider is not None else None
    return EnvironmentInfo(
        os=f"{platform.system()} {platform.release()} {platform.machine()}",
        python=sys.version.split()[0],
        tool_version=tool_version(),
        ollama_version=ver if cfg.provider == "ollama" else None,
        offline_guard=network_guard_active(),
        model_server=models.guard.owner if models.guard is not None else None,
    )


def _settings(cfg: ReaderConfig) -> EngineSettings:
    return EngineSettings(
        model=cfg.model,
        retry_dpi=cfg.retry_dpi,
        ocr_retries=cfg.ocr_retries,
        max_recipe_revisions=cfg.max_recipe_revisions,
        learn_recipes=cfg.learn_recipes,
        keep_files=cfg.keep_files,
        tool_version=tool_version(),
    )


@dataclass
class _Runs:
    recorder: Any = None
    lookup: Any = None
    resetter: Any = None
    cancels: Any = None
    sink: Any = None
    checks: list[Any] = field(default_factory=list)
    closers: list[Any] = field(default_factory=list)


def _local_runs(cfg: ReaderConfig, events_file: Path) -> _Runs:
    if not cfg.record_runs:
        return _Runs()
    from adapters.telemetry.cancels import SqliteRunCancels
    from adapters.telemetry.reset import SqliteLogResetter
    from adapters.telemetry.run_lookup import SqliteReadinessCheck, SqliteRunLookup
    from adapters.telemetry.sqlite import AsyncRunStore, SqliteRunStore

    run_db = cfg.run_db or cfg.out_dir / "ocr-reader.db"
    runs = AsyncRunStore(SqliteRunStore(run_db))
    recorder = traced(runs, keep_file_name=not cfg.content_free_log)
    return _Runs(
        recorder=recorder,
        lookup=SqliteRunLookup(run_db, runs.flush),
        resetter=SqliteLogResetter(run_db, runs.flush, event_files=[events_file], run_files=[cfg.out_dir / RUNS_FILE]),
        cancels=SqliteRunCancels(run_db, runs.flush),
        sink=recorder,
        checks=[SqliteReadinessCheck(run_db)],
        closers=[runs.close],
    )


def _sidecar(cfg: ReaderConfig, socket: Path, ocr: Any, llm: Any) -> tuple[_Models, _Runs]:
    from adapters.sidecar_client import (
        SidecarEventSink,
        SidecarLanguageModel,
        SidecarLink,
        SidecarLogResetter,
        SidecarReadinessCheck,
        SidecarRunCancels,
        SidecarRunLookup,
        SidecarRunRecorder,
        SidecarVisionOCR,
    )
    from application.runs import job_scope

    link = SidecarLink(socket, left=job_scope.remaining)
    link.hello()
    models = _Models(ocr or SidecarVisionOCR(link), llm or SidecarLanguageModel(link))
    runs = _Runs(sink=SidecarEventSink(link), checks=[SidecarReadinessCheck(link)])
    if cfg.record_runs:
        runs.recorder, runs.lookup = SidecarRunRecorder(link), SidecarRunLookup(link)
        runs.resetter, runs.cancels = SidecarLogResetter(link), SidecarRunCancels(link)
    return models, runs


def build_service(
    config: ReaderConfig | None = None,
    *,
    store: Any = None,
    recipes: Any = None,
    events: Any = None,
    ocr: Any = None,
    llm: Any = None,
) -> ParseStatementService:
    cfg = config or ReaderConfig()
    _harden(cfg)
    events_file = cfg.events_file or cfg.out_dir / "events.jsonl"
    if cfg.sidecar_socket is not None:
        models, runs = _sidecar(cfg, cfg.sidecar_socket, ocr, llm)
    else:
        models, runs = _models(cfg, ocr, llm), _local_runs(cfg, events_file)
    sinks: list[Any] = [runs.sink] if runs.sink is not None else []
    if not cfg.content_free_log:
        sinks = [LoggingEventSink(), JsonlEventSink(events_file), *sinks]
    return ParseStatementService(
        reader=_reader(cfg),
        store=store or (CappedArtifactStore if cfg.content_free_log else FsArtifactStore)(cfg.out_dir),
        banks=TomlBankRegistry(*cfg.extra_bank_registries),
        ocr=models.ocr,
        llm=models.llm,
        recipes=recipes if recipes is not None else FsRecipeStore(cfg.recipes_dir),
        events=events or MultiEventSink(*sinks),
        recorder=runs.recorder,
        runs=runs.lookup,
        log_reset=runs.resetter,
        cancels=runs.cancels,
        settings=_settings(cfg),
        environment=lambda: _environment(cfg, models),
        clock=SystemClock(),
        closers=[*models.closers, *runs.closers],
        checks=[*runs.checks, *models.checks],
    )


def build_views() -> SurfaceViews:
    return SurfaceViews()


def build_worker_service(config: ReaderConfig | None = None) -> ParseStatementService:
    cfg = (config or ReaderConfig()).model_copy(
        update={"provider": "none", "offline_guard": True, "learn_recipes": False, "keep_files": "never"}
    )
    _harden(cfg)
    models = _models(cfg, None, None)
    return ParseStatementService(
        reader=_reader(cfg),
        store=DiscardArtifactStore(),
        banks=TomlBankRegistry(),
        ocr=models.ocr,
        recipes=MemoryRecipeStore(include_builtin=True),
        settings=_settings(cfg),
        environment=lambda: _environment(cfg, models),
        clock=SystemClock(),
    )
