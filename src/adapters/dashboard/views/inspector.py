from __future__ import annotations

from typing import Any

from adapters.dashboard.actions import Result
from adapters.dashboard.context import DashboardContext
from adapters.dashboard.views.jobs import said

HOST = (
    "It is not running. Start it in its container with: docker compose up -d. On the host it is started by hand, "
    "because it can run any command as you: make server mcp."
)
TEXTS = {
    "off": "It is off.",
    "starting": "It is starting.",
    "on": "It is on.",
    "stopping": "It is stopping.",
    "failed": "It did not start. See the log of the inspector container.",
    "unavailable": "The inspector container does not answer. Start it with: docker compose up -d inspector",
}
ACTIONS = {"on": "off", "starting": "off", "off": "on", "failed": "on"}


def inspector(context: DashboardContext, csrf: str, last: Result | None) -> dict[str, Any]:
    state = "host" if context.inspector is None else context.inspector.state()
    return {
        "csrf": csrf,
        "state": state,
        "text": HOST if state == "host" else TEXTS.get(state, state),
        "url": context.inspector_url if state == "on" else None,
        "action": ACTIONS.get(state),
        "said": said(last) if last is not None and not last.ok else None,
    }
