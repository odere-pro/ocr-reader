"""The page that turns the MCP Inspector on and off."""

from __future__ import annotations

from adapters.dashboard.actions import Result, button
from adapters.dashboard.context import DashboardContext
from adapters.dashboard.markup import esc, page

REFRESH_S = 2
TEXTS = {
    "off": "It is off.",
    "starting": "It is starting.",
    "on": "It is on.",
    "stopping": "It is stopping.",
    "failed": "It did not start. See the log of the inspector container.",
    "unavailable": "The inspector container does not answer. Start it with: docker compose up -d inspector",
}


def inspector_page(context: DashboardContext, csrf: str, last: Result | None) -> bytes:
    intro = "<h2>MCP Inspector</h2><p>A web page to try the tools of the MCP server by hand.</p>"
    if context.inspector is None:
        body = (
            "<p>It is not running. Start it in its container with <code>docker compose up -d</code>. On the host it is "
            "started by hand, because it can run any command as you: <code>make dev-mcp</code>.</p>"
            "<p><button disabled>Turn on</button></p>"
        )
        return page("MCP Inspector", intro + body)
    state = context.inspector.state()
    body = f"<p>{esc(TEXTS.get(state, state))}</p>"
    if last is not None and not last.ok:
        body += f'<p class="err">{esc(last.at)}: {esc(last.text)}</p>'
    if state == "on":
        url = esc(context.inspector_url)
        body += f'<p><a href="{url}" target="_blank" rel="noreferrer noopener">Open the MCP Inspector</a></p>'
    if state in ("on", "starting"):
        body += button("/inspector/off", "Turn off", csrf)
    elif state in ("off", "failed"):
        body += button("/inspector/on", "Turn on", csrf)
    return page("MCP Inspector", intro + body, refresh_s=REFRESH_S if state in ("starting", "stopping") else 0)
