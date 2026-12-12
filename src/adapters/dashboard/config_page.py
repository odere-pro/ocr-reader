"""The settings the dashboard read at its start. Shown only: they are changed in the config file.

A new setting is named in ``GROUPS`` or in ``HIDDEN``.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from adapters.dashboard.actions import Result, button
from adapters.dashboard.context import DashboardContext
from adapters.dashboard.markup import card, esc, page, table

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
    "Network": ("allowed_model_hosts", "allowed_model_servers", "verify_model_server", "offline_guard"),
}
HIDDEN: frozenset[str] = frozenset()
TIPS = {
    "Model": "Which local model is used and how. It must run on this computer.",
    "Reading": "How files are read.",
    "Storage": "Where results and logs are kept.",
    "Network": "What the app may talk to.",
}
INSPECTOR = '<p><a href="/inspector">Turn the MCP Inspector on or off</a></p>'


def _address(url: str) -> str:
    """Host and port only: never a password or a query."""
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


def config_page(context: DashboardContext, csrf: str, last: Result | None) -> bytes:
    if context.config is None:
        return page("Config", "<h2>Config</h2><p>This dashboard was started without a config.</p>")
    intro = (
        f"<h2>Config</h2><p>Source: {esc(context.config_source)}. These are the settings as read by the dashboard at "
        f"its start. Each server reads its own once. {esc(context.config_change)}</p>"
    )
    cards = "".join(card(g, table(rows), help_text=TIPS[g]) for g, rows in config_rows(context.config).items())
    return page(
        "Config",
        intro + card("Connection", _connection(context, csrf, last)) + card("MCP Inspector", INSPECTOR) + cards,
    )


def _connection(context: DashboardContext, csrf: str, last: Result | None) -> str:
    if context.check_model is None:
        return "<p>There is no model here (provider none). Scans and photos are not read.</p>"
    shown = f'<p class="{"ok" if last.ok else "err"}">{esc(last.at)}: {esc(last.text)}</p>' if last else ""
    return shown + button("/config/check", "Check connection", csrf)
