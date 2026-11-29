"""Is the configured model server there, local, and does it have the model? For the dashboard's button."""

from __future__ import annotations

from typing import Any

from adapters.models import DEFAULT_URLS, ProviderError, make_client
from domain.errors import UntrustedServer
from domain.local_model import is_cloud_model
from security import NetworkBlockedError, check_model_server, require_loopback_url

TIMEOUT_S = 5.0
REMOTE = "The model runs on another server, so it is refused."


def check_model(cfg: Any) -> tuple[bool, str]:
    """Fixed words only: nothing of what the server answered."""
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
    except ProviderError:
        return False, f"{cfg.provider} does not answer."
    finally:
        client.close()
    if cfg.model in models or f"{cfg.model}:latest" in models:
        return True, f"{cfg.provider} answers and has {cfg.model}."
    return False, f"{cfg.provider} answers, but {cfg.model} is not installed."
