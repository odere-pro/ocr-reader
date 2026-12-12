"""HTML building blocks. Every value is escaped here.

A narrow column breaks its name after an underscore.
"""

from __future__ import annotations

import html
import itertools
import sqlite3
from collections.abc import Mapping
from typing import Any
from urllib.parse import quote, urlencode

from adapters.dashboard.style import CSS
from adapters.dashboard.tips import COLUMNS, NAV

NAV_PATHS = {"Overview": "/", "MCP Inspector": "/inspector/open"}
_ids = itertools.count(1)


def esc(v: Any) -> str:
    return html.escape("" if v is None else str(v))


def fmt(v: Any) -> str:
    if v is None:
        return "–"
    if isinstance(v, float):
        return f"{v:,.4g}" if abs(v) < 1 else f"{v:,.2f}"
    return esc(v)


def pct(v: Any) -> str:
    return "–" if v is None else f"{100 * float(v):.1f}%"


def tip(label: str, text: str, tag: str = "span") -> str:
    """``label`` (HTML) with a help text on hover or keyboard focus."""
    name = f"tip{next(_ids)}"
    return (
        f'<{tag} class="tip" tabindex="0" aria-describedby="{name}">{label}'
        f'<span class="tt" role="tooltip" id="{name}">{esc(text)}</span></{tag}>'
    )


def heading(column: str) -> str:
    text = COLUMNS.get(column)
    label = esc(column).replace("_", "_<wbr>")
    return f"<th>{tip(label, text) if text else label}</th>"


def badge(level: Any) -> str:
    return f'<span class="lv lv-{esc(level)}">{esc(level)}</span>'


def card(title: str, body: str, *, kind: str = "", help_text: str = "") -> str:
    head = tip(esc(title), help_text) if help_text else esc(title)
    return f'<div class="card fit {kind}"><h2>{head}</h2>{body}</div>'


def bar(done: int, total: int) -> str:
    text = f"{done} of {total} pages"
    return f'<progress value="{done}" max="{total}" aria-label="{text}"></progress> {text}'


def field(name: str, value: str, help_text: str, control: str) -> str:
    """A labelled form control with a help text; ``control`` takes ``{attrs}``."""
    tid = f"tip{next(_ids)}"
    attrs = f'name="{esc(name)}" aria-describedby="{tid}"'
    inner = control.replace("{attrs}", attrs).replace("{value}", esc(value))
    label = esc(name.replace("_", " "))
    return f'<label class="f">{label}{inner}<span class="tt" role="tooltip" id="{tid}">{esc(help_text)}</span></label>'


def plain(value: str) -> str:
    """Escaped, and never read as a place to fill in by ``field``."""
    return esc(value).replace("{", "&#123;")


def select(value: str, choices: list[str], *, empty: bool = True) -> str:
    """The control for ``field``: a list of choices, with the current value kept even when it is not in it."""
    known = choices if not value or value in choices else [value, *choices]
    options = "".join(
        f'<option value="{plain(c)}"{" selected" if c == value else ""}>{plain(c)}</option>' for c in known
    )
    everything = '<option value="">all</option>' if empty else ""
    return f"<select {{attrs}}>{everything}{options}</select>"


def link(path: str, query: Mapping[str, Any], text: str, *, on: bool = True) -> str:
    if not on:
        return f'<span class="off">{esc(text)}</span>'
    given = {k: v for k, v in query.items() if v not in ("", None)}
    return f'<a href="{esc(path + ("?" + urlencode(given) if given else ""))}">{esc(text)}</a>'


def notes(lines: list[str]) -> str:
    return "".join(f'<p class="err">Ignored: {esc(line)}</p>' for line in lines)


def table(rows: list[sqlite3.Row] | list[dict[str, Any]], link_col: str | None = None) -> str:
    if not rows:
        return '<p class="muted">No data yet.</p>'
    cols = list(rows[0].keys())
    head = "".join(heading(c) for c in cols)
    body = []
    for r in rows:
        cells = []
        for c in cols:
            v = r[c]
            cls = "num" if isinstance(v, int | float) else ""
            if c == "status":
                cls = esc(v)
            text = fmt(v)
            if c == link_col and v:
                text = run_link(v)
            cells.append(f'<td class="{cls}">{text}</td>')
        body.append("<tr>" + "".join(cells) + "</tr>")
    return f"<table><tr>{head}</tr>{''.join(body)}</table>"


def run_link(run_id: Any) -> str:
    return f'<a href="/run/{quote(str(run_id), safe="")}">{esc(run_id)}</a>' if run_id else ""


def trend_svg(days: list[sqlite3.Row]) -> str:
    if not days:
        return '<p class="muted">No runs yet.</p>'
    w, h, pad = 760, 180, 28
    n = len(days)
    bw = max(4, (w - 2 * pad) / n * 0.6)
    peak = max(d["jobs"] for d in days) or 1
    parts, points = [], []
    for i, d in enumerate(days):
        x = pad + (i + 0.5) * (w - 2 * pad) / n
        y0 = h - pad
        for key, color in (("ok", "var(--ok)"), ("needs_review", "var(--warn)"), ("failed", "var(--bad)")):
            bh = (h - 2 * pad) * (d[key] or 0) / peak
            parts.append(
                f'<rect x="{x - bw / 2:.1f}" y="{y0 - bh:.1f}" width="{bw:.1f}" height="{bh:.1f}" '
                f'fill="{color}" opacity=".75"><title>{esc(d["day"])}: {d[key]} {key}</title></rect>'
            )
            y0 -= bh
        if d["straight_through_rate"] is not None:
            points.append(f"{x:.1f},{h - pad - (h - 2 * pad) * d['straight_through_rate']:.1f}")
        if n <= 14 or i % max(1, n // 10) == 0:
            parts.append(f'<text x="{x:.1f}" y="{h - 8}" text-anchor="middle">{esc(d["day"][5:])}</text>')
    if points:
        parts.append(f'<polyline points="{" ".join(points)}" fill="none" stroke="var(--accent)" stroke-width="2"/>')
    parts.append(f'<text x="{pad}" y="14">bars: jobs (ok / needs_review / failed) · line: straight-through rate</text>')
    return f'<svg viewBox="0 0 {w} {h}" width="100%" role="img" aria-label="Daily jobs and STP">{"".join(parts)}</svg>'


def _nav_link(name: str, text: str) -> str:
    path = NAV_PATHS.get(name, f"/{name.lower()}")
    tid = f"tip{next(_ids)}"
    return (
        f'<a class="tip" href="{path}" aria-describedby="{tid}">{name}'
        f'<span class="tt" role="tooltip" id="{tid}">{esc(text)}</span></a>'
    )


def page(title: str, body: str, *, refresh_s: int = 0) -> bytes:
    nav = "".join(_nav_link(name, text) for name, text in NAV.items())
    refresh = f"<meta http-equiv=refresh content={refresh_s}>" if refresh_s else ""
    return (
        f"<!doctype html><html lang=en><head><meta charset=utf-8><meta name=viewport content='width=device-width,"
        f"initial-scale=1'>{refresh}<title>{esc(title)}</title><style>{CSS}</style></head><body><header><b>ocr-reader</b>"
        f"{nav}</header><main>{body}</main></body></html>"
    ).encode()
