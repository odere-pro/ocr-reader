from __future__ import annotations

from typing import Any

from adapters.models import DEFAULT_URLS, ProviderError, make_client
from adapters.models.digest import evaluated_digests
from domain.kernel.errors import ModelNotEvaluated, UntrustedServer, is_cloud_model
from security import NetworkBlockedError, check_model_server, require_loopback_url

TIMEOUT_S = 5.0
REMOTE = "The model runs on another server, so it is refused."


def check_model(cfg: Any) -> tuple[bool, str]:
    if is_cloud_model(cfg.model):
        return False, REMOTE
    url = cfg.base_url or DEFAULT_URLS[cfg.provider]
    try:
        require_loopback_url(url)
        if cfg.verify_model_server:
            check_model_server(url, tuple(cfg.allowed_model_servers))
    except NetworkBlockedError:
        return False, "The address is not on this computer, so it was not called."
    except UntrustedServer:
        return False, "Another program answers on the port of the model server."
    client = make_client(cfg.provider, url, timeout=TIMEOUT_S, allowed_hosts=cfg.allowed_model_hosts)
    try:
        models = client.list_models()
        if client.runs_remotely(cfg.model):
            return False, REMOTE
        if digest := evaluated_digests(cfg, client):
            digest.check(cfg.model)
    except ModelNotEvaluated as exc:
        return False, f"{exc}: run the eval and record its digest (docs/models.md)."
    except ProviderError:
        return False, f"{cfg.provider} does not answer."
    finally:
        client.close()
    if cfg.model in models or f"{cfg.model}:latest" in models:
        return True, f"{cfg.provider} answers and has {cfg.model}."
    return False, f"{cfg.provider} answers, but {cfg.model} is not installed."
