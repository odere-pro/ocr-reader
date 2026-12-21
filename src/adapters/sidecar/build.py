from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from adapters.sidecar.handlers import Handlers, ModelPorts, model_door
from adapters.sidecar.routes import EvalSetup, load_eval_setup
from adapters.sidecar.settings import SidecarSettings
from domain.kernel.errors import ConfigurationError, ModelUnavailable


class RouteKeyMissing(ConfigurationError):
    def __init__(self, routes: tuple[str, ...]) -> None:
        super().__init__(f"no key for the eval route {', '.join(routes)}")
        self.routes = routes


class ModelsOff:
    def transcribe(self, *args: Any, **kwargs: Any) -> Any:
        raise ModelUnavailable("the sidecar has no model provider")

    def complete_json(self, *args: Any, **kwargs: Any) -> Any:
        raise ModelUnavailable("the sidecar has no model provider")


@dataclass
class Sidecar:
    handlers: Handlers
    time_limit_s: float
    closers: list[Callable[[], Any]] = field(default_factory=list)


def _telemetry(cfg: SidecarSettings) -> dict[str, Any]:
    from adapters.sidecar.store_ops import StoreOps
    from adapters.telemetry.cancels import SqliteRunCancels
    from adapters.telemetry.private import traced
    from adapters.telemetry.reset import SqliteLogResetter
    from adapters.telemetry.run_lookup import SqliteReadinessCheck, SqliteRunLookup
    from adapters.telemetry.sqlite import SqliteRunStore

    run_db = cfg.run_db or cfg.out_dir / "ocr-reader.db"
    store = SqliteRunStore(run_db)
    recorder = traced(store, keep_file_name=not cfg.content_free_log)
    return {
        "events": recorder,
        "recorder": recorder,
        "lookup": SqliteRunLookup(run_db),
        "cancels": SqliteRunCancels(run_db),
        "resetter": SqliteLogResetter(run_db, lambda: None),
        "checks": [SqliteReadinessCheck(run_db)],
        "extra": StoreOps(run_db, store).handlers(),
        "close": store.close,
    }


def _eval_ports(cfg: SidecarSettings, keys: Mapping[str, str], setup: EvalSetup) -> dict[str, Any]:
    from adapters.models.local import NO_GATE, LocalLanguageModel, LocalVisionOCR
    from adapters.models.router import RouterProvider

    ports: dict[str, ModelPorts] = {}
    closers: list[Callable[[], Any]] = []
    for route in setup.routes if cfg.profile == "eval" else ():
        common: dict[str, Any] = {"key": keys.get(route.key_env, ""), "provider": route.provider}
        common |= {"transport": setup.transport}
        vision = RouterProvider(route.base_url, timeout=cfg.model_timeout_s, max_tokens=cfg.max_tokens, **common)
        text = RouterProvider(route.base_url, timeout=cfg.text_timeout_s, max_tokens=2048, **common)
        ports[route.name] = ModelPorts(LocalVisionOCR(vision, gate=NO_GATE), LocalLanguageModel(text, gate=NO_GATE))
        closers += [vision.close, text.close]
    return {"ports": ports, "closers": closers}


def build_sidecar(
    cfg: SidecarSettings,
    keys: Mapping[str, str],
    *,
    router_base_url: str | None = None,
    setup: EvalSetup | None = None,
) -> Sidecar:
    from adapters.models import DEFAULT_URLS, make_client
    from adapters.models.digest import evaluated_digests
    from adapters.models.http import ModelServerCheck, check_model_host, new_http_client
    from adapters.models.local import NO_GATE, LocalLanguageModel, LocalVisionOCR, ServerGuard

    chosen = setup or load_eval_setup(router_base_url)
    if cfg.provider == "none":
        return _without_models(cfg, keys, chosen, DEFAULT_URLS["ollama"])
    url = cfg.base_url or DEFAULT_URLS[cfg.provider]
    door = model_door(
        url,
        time_limit_s=cfg.model_timeout_s,
        max_concurrent_calls=cfg.max_concurrent_model_calls,
        keys=keys,
        profile=cfg.profile,
        setup=chosen,
    )
    if cfg.profile == "eval" and (missing := door.gateway.missing_keys()):
        raise RouteKeyMissing(missing)
    hosts = tuple(cfg.allowed_model_hosts)
    shared = new_http_client(check_model_host(url, hosts))
    common: dict[str, Any] = {"num_ctx": cfg.num_ctx, "keep_alive": cfg.keep_alive, "think": cfg.think}
    common |= {"allowed_hosts": cfg.allowed_model_hosts, "client": shared}
    vision = make_client(cfg.provider, cfg.base_url, timeout=cfg.model_timeout_s, max_tokens=cfg.max_tokens, **common)
    text = make_client(cfg.provider, cfg.base_url, timeout=cfg.text_timeout_s, max_tokens=2048, **common)
    digest = evaluated_digests(cfg, vision)
    guard = ServerGuard(url, tuple(cfg.allowed_model_servers), enabled=cfg.verify_model_server)
    telemetry = _telemetry(cfg)
    routed = _eval_ports(cfg, keys, chosen)
    handlers = Handlers(
        door=door,
        ocr=LocalVisionOCR(vision, guard=guard, digest=digest, gate=NO_GATE),
        llm=LocalLanguageModel(text, guard=guard, digest=digest, gate=NO_GATE),
        events=telemetry["events"],
        recorder=telemetry["recorder"],
        lookup=telemetry["lookup"],
        cancels=telemetry["cancels"],
        resetter=telemetry["resetter"],
        checks=[*telemetry["checks"], ModelServerCheck(shared, cfg.provider)],
        routed=routed["ports"],
        extra=telemetry["extra"],
    )
    closers = [*routed["closers"], text.close, vision.close, shared.close, telemetry["close"]]
    return Sidecar(handlers, cfg.model_timeout_s, closers)


def _without_models(cfg: SidecarSettings, keys: Mapping[str, str], chosen: EvalSetup, url: str) -> Sidecar:
    door = model_door(url, time_limit_s=cfg.model_timeout_s, max_concurrent_calls=1, keys=keys, setup=chosen)
    telemetry, off = _telemetry(cfg), ModelsOff()
    handlers = Handlers(
        door=door,
        ocr=off,  # type: ignore[arg-type]
        llm=off,  # type: ignore[arg-type]
        events=telemetry["events"],
        recorder=telemetry["recorder"],
        lookup=telemetry["lookup"],
        cancels=telemetry["cancels"],
        resetter=telemetry["resetter"],
        checks=list(telemetry["checks"]),
        extra=telemetry["extra"],
    )
    return Sidecar(handlers, cfg.model_timeout_s, [telemetry["close"]])
