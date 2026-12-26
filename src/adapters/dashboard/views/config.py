from __future__ import annotations

from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from adapters.dashboard.actions import Result
from adapters.dashboard.context import DashboardContext
from adapters.dashboard.views.cells import table
from adapters.dashboard.views.jobs import said

GROUPS: dict[str, tuple[str, ...]] = {
    "Model": (
        *("provider", "base_url", "model", "num_ctx", "max_tokens", "think", "keep_alive"),
        *("model_timeout_s", "text_timeout_s", "max_concurrent_model_calls"),
    ),
    "Reading": (
        *("dpi", "retry_dpi", "max_image_side", "min_text_chars", "max_bytes", "ocr_retries"),
        *("learn_recipes", "max_recipe_revisions"),
    ),
    "Storage": (
        *("out_dir", "recipes_dir", "run_db", "events_file", "extra_bank_registries"),
        *("record_runs", "content_free_log", "keep_files"),
    ),
    "Network": (
        *("allowed_model_hosts", "allowed_model_servers", "verify_model_server", "offline_guard"),
        *("model_digests", "sidecar_socket"),
    ),
}
HIDDEN: frozenset[str] = frozenset()
TIPS = {
    "Model": "Which local model is used and how. It must run on this computer.",
    "Reading": "How files are read.",
    "Storage": "Where results and logs are kept.",
    "Network": "What the app may talk to.",
}


def _address(url: str) -> str:
    try:
        parts = urlsplit(url)
        host = f"[{parts.hostname}]" if parts.hostname and ":" in parts.hostname else parts.hostname
        return f"{parts.scheme}://{host}" + (f":{parts.port}" if parts.port else "") if host else "(not an address)"
    except ValueError:
        return "(not an address)"


def _show(name: str, value: Any) -> str:
    if value is None:
        return "(default)"
    if name == "base_url":
        return _address(str(value))
    if isinstance(value, Path):
        home = Path.home()
        return f"~/{value.relative_to(home)}" if value.is_relative_to(home) else str(value)
    if isinstance(value, (list, tuple)):
        return ", ".join(_show("", v) for v in value) or "(none)"
    return str(value)


def config_rows(config: Any) -> dict[str, list[dict[str, str]]]:
    fields = type(config).model_fields
    out: dict[str, list[dict[str, str]]] = {}
    for group, names in GROUPS.items():
        rows = []
        for name in names:
            value = getattr(config, name)
            default = fields[name].get_default(call_default_factory=True)
            if fields[name].validate_default and isinstance(default, Path):
                default = default.expanduser()
            shown, usual = _show(name, value), _show(name, default)
            rows.append(
                {"setting": name, "value": shown, "default": usual, "changed": "yes" if value != default else ""}
            )
        out[group] = rows
    return out


def config(context: DashboardContext, csrf: str, last: Result | None) -> dict[str, Any]:
    groups = {} if context.config is None else config_rows(context.config)
    return {
        "csrf": csrf,
        "available": context.config is not None,
        "source": context.config_source,
        "change": context.config_change,
        "can_check": context.check_model is not None,
        "said": said(last),
        "groups": [{"name": name, "help": TIPS[name], "table": table(rows)} for name, rows in groups.items()],
    }
