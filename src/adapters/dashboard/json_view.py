"""JSON as indented, colored, read-only HTML. Every token is escaped."""

from __future__ import annotations

import json
from typing import Any

from adapters.dashboard.markup import esc

INDENT = "  "


def json_html(value: Any) -> str:
    return f'<pre class="json" tabindex="0">{_value(value, "")}</pre>'


def stored_json(text: str | None) -> str:
    """Stored JSON text; shown as it is when it cannot be read."""
    try:
        return json_html(json.loads(text or "{}"))
    except (ValueError, RecursionError):
        return f'<pre class="json" tabindex="0">{esc(text)}</pre>'


def _value(value: Any, pad: str) -> str:
    if isinstance(value, dict):
        items = [f'<span class="jk">{_quoted(str(k))}</span>: {_value(v, pad + INDENT)}' for k, v in value.items()]
        return _block("{", items, "}", pad)
    if isinstance(value, list):
        return _block("[", [_value(v, pad + INDENT) for v in value], "]", pad)
    if isinstance(value, str):
        return f'<span class="js">{_text(value, pad + INDENT)}</span>'
    if value is None or isinstance(value, bool):
        return f'<span class="jn">{json.dumps(value)}</span>'
    return f'<span class="jd">{esc(json.dumps(value))}</span>'


def _block(opening: str, items: list[str], closing: str, pad: str) -> str:
    if not items:
        return opening + closing
    inner = f",\n{pad}{INDENT}".join(items)
    return f"{opening}\n{pad}{INDENT}{inner}\n{pad}{closing}"


def _quoted(text: str) -> str:
    return esc(json.dumps(text, ensure_ascii=False))


def _text(text: str, pad: str) -> str:
    """A text of several lines keeps its line breaks, indented under its key."""
    if "\n" not in text:
        return _quoted(text)
    return "".join(f"\n{pad}{esc(line)}" for line in text.splitlines())
