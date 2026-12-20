from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from adapters.sidecar.handlers import Handlers, model_door
from adapters.sidecar.settings import SidecarSettings


@dataclass
class Sidecar:
    handlers: Handlers
    time_limit_s: float
    closers: list[Callable[[], Any]] = field(default_factory=list)


def _telemetry(cfg: SidecarSettings) -> dict[str, Any]:
    from adapters.telemetry.private import traced
    from adapters.telemetry.run_lookup import SqliteReadinessCheck, SqliteRunLookup
    from adapters.telemetry.sqlite import SqliteRunStore

    run_db = cfg.run_db or cfg.out_dir / "ocr-reader.db"
    store = SqliteRunStore(run_db)
    recorder = traced(store, keep_file_name=not cfg.content_free_log)
    return {
        "events": recorder,
        "recorder": recorder,
        "lookup": SqliteRunLookup(run_db),
        "checks": [SqliteReadinessCheck(run_db)],
        "close": store.close,
    }


def build_sidecar(cfg: SidecarSettings, keys: Mapping[str, str]) -> Sidecar:
    from adapters.models import DEFAULT_URLS, make_client
    from adapters.models.digest import evaluated_digests
    from adapters.models.http import ModelServerCheck, check_model_host, new_http_client
    from adapters.models.local import LocalLanguageModel, LocalVisionOCR, ServerGuard, configure_model_gate

    configure_model_gate(cfg.max_concurrent_model_calls)
    url = cfg.base_url or DEFAULT_URLS[cfg.provider]
    hosts = tuple(cfg.allowed_model_hosts)
    shared = new_http_client(check_model_host(url, hosts))
    common: dict[str, Any] = {"num_ctx": cfg.num_ctx, "keep_alive": cfg.keep_alive, "think": cfg.think}
    common |= {"allowed_hosts": cfg.allowed_model_hosts, "client": shared}
    vision = make_client(cfg.provider, cfg.base_url, timeout=cfg.model_timeout_s, max_tokens=cfg.max_tokens, **common)
    text = make_client(cfg.provider, cfg.base_url, timeout=cfg.text_timeout_s, max_tokens=2048, **common)
    digest = evaluated_digests(cfg, vision)
    guard = ServerGuard(url, tuple(cfg.allowed_model_servers), enabled=cfg.verify_model_server)
    telemetry = _telemetry(cfg)
    door = model_door(
        url, time_limit_s=cfg.model_timeout_s, max_concurrent_calls=cfg.max_concurrent_model_calls, keys=keys
    )
    handlers = Handlers(
        door=door,
        ocr=LocalVisionOCR(vision, guard=guard, digest=digest),
        llm=LocalLanguageModel(text, guard=guard, digest=digest),
        events=telemetry["events"],
        recorder=telemetry["recorder"],
        lookup=telemetry["lookup"],
        checks=[*telemetry["checks"], ModelServerCheck(shared, cfg.provider)],
    )
    return Sidecar(handlers, cfg.model_timeout_s, [text.close, vision.close, shared.close, telemetry["close"]])
